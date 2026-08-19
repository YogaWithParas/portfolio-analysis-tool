<#
.SYNOPSIS
    PreToolUse guard that makes ticket-reviewer operationally read-only.

.DESCRIPTION
    ticket-reviewer has no Write/Edit/NotebookEdit tools, but it does have Bash so
    it can run tests and inspect git. A shell is a general-purpose mutation device,
    so the tool allowlist alone is not sufficient. This hook inspects each shell
    command and denies anything that could mutate source, dependencies, git state
    or project configuration.

    Policy is DENY BY DEFAULT: an unrecognised command is denied, not allowed.

    The guard only applies in reviewer context. Coordinator and Builder pass
    through untouched, so this hook can be registered project-wide.

.PARAMETER SelfTest
    Runs the built-in test suite and exits non-zero if any case fails.
    Run this after any edit to this file.

.PARAMETER TestCommand
    Evaluate a single command string against reviewer policy and print the verdict.

.NOTES
    Contract: exit 0 and print nothing  -> defer to normal permission flow (allow).
              exit 0 and print deny JSON -> block the call with a reason.
    We never emit "allow", because that would bypass the user's other permission
    rules. The guard's job is to subtract permissions, never to add them.
#>

[CmdletBinding()]
param(
    [switch]$SelfTest,
    [string]$TestCommand
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# --------------------------------------------------------------------------
# Reviewer detection
# --------------------------------------------------------------------------
# Preferred signal: the runtime names the agent in the hook payload. Field
# naming has varied across Claude Code versions, so several keys are checked.
# Fallback signal: a sentinel file written by implementation-coordinator
# immediately before invoking the reviewer. A sentinel older than 60 minutes is
# treated as stale and ignored, so a crashed run cannot permanently lock the
# coordinator out of its own commits.

$script:SentinelMaxAgeMinutes = 60

function Test-ReviewerContext {
    param([psobject]$Payload)

    if ($null -ne $Payload) {
        foreach ($key in @('agent_name','subagent_name','agent_type','subagent_type','agent')) {
            $val = $null
            try { $val = $Payload.$key } catch { $val = $null }
            if ($val -and ("$val" -match 'ticket-reviewer')) { return $true }
        }
    }

    if ($env:PDE_REVIEWER_ACTIVE -eq '1') { return $true }

    # Built with Join-Path rather than a literal separator so the same script
    # works when exercised on a non-Windows CI runner.
    $candidates = @(
        (Join-Path (Split-Path -Parent $PSScriptRoot) '.reviewer-active')
    )
    if ($null -ne $Payload) {
        try {
            if ($Payload.cwd) {
                $candidates += (Join-Path (Join-Path "$($Payload.cwd)" '.claude') '.reviewer-active')
            }
        } catch { }
    }

    foreach ($sentinel in $candidates) {
        if (Test-Path -LiteralPath $sentinel) {
            try {
                # -Force is required: the sentinel is a dotfile, and Get-Item
                # skips hidden items without it on both Windows and Linux.
                $item = Get-Item -LiteralPath $sentinel -Force
                $age  = (Get-Date) - $item.LastWriteTime
                if ($age.TotalMinutes -le $script:SentinelMaxAgeMinutes) { return $true }
            } catch { }
        }
    }

    return $false
}

# --------------------------------------------------------------------------
# Policy
# --------------------------------------------------------------------------

# Denied outright. Checked BEFORE the allowlist so a denied verb can never be
# smuggled past by prefixing it with an allowed one.
$script:DenyPatterns = @(
    # --- git state mutation -------------------------------------------------
    @{ p = '^git\s+(add|commit|push|reset|restore|clean|checkout|switch|rebase|merge|cherry-pick|revert|am|apply|mv|rm|update-ref|filter-branch|filter-repo|gc|prune|fetch|pull|init|clone|bisect|notes|replace)\b'; why = 'mutating git subcommand' },
    @{ p = '^git\s+tag\s+(-[adfsDF]|--delete|--force|--annotate|--sign)'; why = 'git tag mutation' },
    @{ p = '^git\s+branch\s+(-[dDmMcC]|--delete|--move|--copy|--force)';   why = 'git branch mutation' },
    @{ p = '^git\s+stash\s+(?!list|show)';                                  why = 'git stash mutation' },
    @{ p = '^git\s+config\s+(?!--get|--list|-l\b)';                         why = 'git config write' },
    @{ p = '^git\s+remote\s+(add|remove|rm|rename|set-url|prune|update)\b'; why = 'git remote mutation' },
    @{ p = '^git\s+submodule\s+(add|update|deinit|sync)\b';                 why = 'git submodule mutation' },
    @{ p = '^git\s+worktree\s+(add|remove|prune|move|lock|unlock)\b';       why = 'git worktree mutation' },
    @{ p = '^git\s+reflog\s+(delete|expire)\b';                             why = 'git reflog mutation' },
    @{ p = '^git\s+(sparse-checkout|maintenance)\b';                        why = 'git working-tree/config mutation' },

    # --- filesystem mutation ------------------------------------------------
    @{ p = '(^|[\s;(])(remove-item|ri\b|rm\b|rmdir|rd\b|del\b|erase\b|unlink\b)';                       why = 'file deletion' },
    @{ p = '(^|[\s;(])(set-content|add-content|clear-content|out-file|new-item|ni\b|set-itemproperty|new-itemproperty|rename-item|move-item|copy-item|mi\b|cpi\b)'; why = 'file write cmdlet' },
    @{ p = '(^|[\s;(])(mv\b|cp\b|ln\b|touch\b|truncate\b|dd\b|mkdir\b|md\b|tee\b|install\b|chmod\b|chown\b|attrib\b)';                     why = 'file mutation command' },
    @{ p = '(^|[\s;(])sed\s+(-[a-z]*i|--in-place)';                                                     why = 'in-place edit' },
    @{ p = '(^|[\s;(])(perl|ruby)\s+-[a-z]*i';                                                          why = 'in-place edit' },

    # --- fix / write modes on checkers -------------------------------------
    @{ p = '(\s|^)--fix(\b|=)';           why = 'auto-fix mode' },
    @{ p = '(\s|^)--unsafe-fixes(\b|=)';  why = 'auto-fix mode' },
    @{ p = '(\s|^)--write(\b|=)';         why = 'write mode' },
    @{ p = '(\s|^)--in-place(\b|=)';      why = 'in-place mode' },
    @{ p = '^(ruff|python\s+-m\s+ruff|black|isort|autopep8|yapf)\s+format\b'; why = 'formatter writes files' },
    @{ p = '^(black|isort|autopep8|yapf)\b(?!.*--(check|diff))';             why = 'formatter writes files by default' },

    # --- dependency / environment mutation ---------------------------------
    @{ p = '(^|[\s;(])(pip|pip3)\s+(install|uninstall|download)\b'; why = 'dependency change' },
    @{ p = '(^|[\s;(])uv\s+(add|remove|sync|pip\s+install)\b';      why = 'dependency change' },
    @{ p = '(^|[\s;(])(npm|pnpm|yarn)\s+(i\b|install|add|remove|ci\b)'; why = 'dependency change' },
    @{ p = '(^|[\s;(])(poetry|conda|choco|winget|apt|apt-get|brew)\s+(add|install|remove|update|upgrade)\b'; why = 'dependency change' },

    # --- inline interpreters that can write --------------------------------
    @{ p = '^(python|python3|py)\s+(-c|-m\s+py_compile)\b'; why = 'inline interpreter can write files' },
    @{ p = '^(pwsh|powershell)\s+-(c|command|e|encodedcommand)\b'; why = 'nested shell bypasses this guard' },
    @{ p = '(^|[\s;(])(bash|sh|zsh|cmd)\s+-c\b'; why = 'nested shell bypasses this guard' },
    @{ p = '(^|[\s;(])(invoke-expression|iex)\b'; why = 'dynamic execution bypasses this guard' }
)

# Allowed. A segment must match one of these AND survive the deny list.
$script:AllowPatterns = @(
    # read-only git
    '^git\s+(status|diff|show|log|rev-parse|grep|ls-files|ls-tree|cat-file|blame|describe|shortlog|rev-list|merge-base|name-rev|symbolic-ref|for-each-ref|check-ignore|count-objects|whatchanged|var|version)\b',
    '^git\s+branch\s*(--list|--all|-a|-v|-vv|--show-current|--contains|--merged|--no-merged)?\s*\S*$',
    '^git\s+tag\s*(-l|--list)?\s*\S*$',
    '^git\s+stash\s+(list|show)\b',
    '^git\s+config\s+(--get|--list|-l)\b',
    '^git\s+remote\s+(-v|show|get-url)\b',
    '^git\s+worktree\s+list\b',

    # tests and static checks, check-mode only
    '^(pytest|py\.test)\b',
    '^(python|python3|py)\s+-m\s+pytest\b',
    '^(ruff)\s+check\b',
    '^(python|python3|py)\s+-m\s+ruff\s+check\b',
    '^mypy\b',
    '^(python|python3|py)\s+-m\s+mypy\b',
    '^pyright\b',
    '^(black|isort)\b(?=.*--(check|diff))',
    '^coverage\s+(report|html|json|xml)\b',

    # read-only inspection
    '^(ls|dir|pwd|cat|type|head|tail|wc|sort|uniq|nl|file|stat|tree|which|where)\b',
    '^(get-childitem|gci|get-content|gc|get-location|get-item|select-string|sls|measure-object|select-object|where-object|foreach-object|test-path|resolve-path|compare-object|format-table|format-list|out-string|convertfrom-json|get-command)\b',
    '^(grep|rg|findstr|fd|find)\b',
    '^(echo|write-output|write-host)\b',
    '^(python|python3|py)\s+(--version|-V)$',
    '^(pip|pip3)\s+(list|show|freeze|--version)\b',
    '^uv\s+pip\s+(list|show|freeze)\b',
    '^(pytest|ruff|mypy|pyright|node|npm)\s+--version$'
)

# --------------------------------------------------------------------------
# Command evaluation
# --------------------------------------------------------------------------

function Split-CommandSegments {
    <#  Split a shell command on separators so that every sub-command is
        evaluated. Prevents "git status && rm -rf src" from passing on the
        strength of its first segment. #>
    param([string]$Command)

    $normalised = $Command -replace '\r?\n', ' ; '
    $parts = [regex]::Split($normalised, '(?:&&|\|\||\||;|`n)')
    return $parts | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' }
}

function Test-HasUnsafeRedirect {
    param([string]$Segment)

    # Strip redirect forms that discard or merge streams; these do not write files.
    $s = $Segment
    $s = $s -replace '2>&1', ''
    $s = $s -replace '2>\s*(/dev/null|NUL|nul|\$null)', ''
    $s = $s -replace '1?>\s*(/dev/null|NUL|nul|\$null)', ''
    return ($s -match '>')
}

function Get-CommandVerdict {
    <# Returns @{ Allowed = [bool]; Reason = [string] } #>
    param([string]$Command)

    if ([string]::IsNullOrWhiteSpace($Command)) {
        return @{ Allowed = $false; Reason = 'empty command' }
    }

    foreach ($segment in (Split-CommandSegments -Command $Command)) {

        $seg = ($segment -replace '\s+', ' ').Trim()
        $segLower = $seg.ToLowerInvariant()

        if (Test-HasUnsafeRedirect -Segment $seg) {
            return @{ Allowed = $false; Reason = "redirect to file in: '$seg'" }
        }

        foreach ($rule in $script:DenyPatterns) {
            if ($segLower -match $rule.p) {
                return @{ Allowed = $false; Reason = "$($rule.why) in: '$seg'" }
            }
        }

        $matched = $false
        foreach ($allow in $script:AllowPatterns) {
            if ($segLower -match $allow) { $matched = $true; break }
        }
        if (-not $matched) {
            return @{ Allowed = $false; Reason = "not on the reviewer allowlist: '$seg'" }
        }
    }

    return @{ Allowed = $true; Reason = 'allowed' }
}

function Write-Deny {
    param([string]$Reason)

    $out = @{
        hookSpecificOutput = @{
            hookEventName          = 'PreToolUse'
            permissionDecision     = 'deny'
            permissionDecisionReason =
                "ticket-reviewer is read-only: $Reason. " +
                'The reviewer reports findings; the builder repairs them. ' +
                'If this command is genuinely required for verification, report it ' +
                'under NON_BLOCKING_NOTES and let the coordinator run it.'
        }
    }
    $out | ConvertTo-Json -Depth 6 -Compress | Write-Output
}

# --------------------------------------------------------------------------
# Self-test
# --------------------------------------------------------------------------

function Invoke-SelfTest {
    $cases = @(
        # --- must be ALLOWED ------------------------------------------------
        @{ cmd = 'git status --porcelain';                      expect = $true },
        @{ cmd = 'git diff HEAD~1..HEAD';                       expect = $true },
        @{ cmd = 'git show abc1234:src/foo.py';                 expect = $true },
        @{ cmd = 'git log --oneline -20';                       expect = $true },
        @{ cmd = 'git rev-parse HEAD';                          expect = $true },
        @{ cmd = 'git grep -n "dropna" -- scripts/';            expect = $true },
        @{ cmd = 'git ls-files';                                expect = $true },
        @{ cmd = 'git stash list';                              expect = $true },
        @{ cmd = 'git branch --show-current';                   expect = $true },
        @{ cmd = 'pytest -q';                                   expect = $true },
        @{ cmd = 'python -m pytest tests/ -v';                  expect = $true },
        @{ cmd = 'ruff check .';                                expect = $true },
        @{ cmd = 'python -m ruff check src/';                   expect = $true },
        @{ cmd = 'mypy src/';                                   expect = $true },
        @{ cmd = 'pyright';                                     expect = $true },
        @{ cmd = 'ls -la';                                      expect = $true },
        @{ cmd = 'cat pyproject.toml';                          expect = $true },
        @{ cmd = 'grep -rn "TODO" src/';                        expect = $true },
        @{ cmd = 'git log --oneline | head -20';                expect = $true },
        @{ cmd = 'pytest -q 2>&1';                              expect = $true },
        @{ cmd = 'pip list';                                    expect = $true },

        # --- must be DENIED: git state --------------------------------------
        @{ cmd = 'git add .';                                   expect = $false },
        @{ cmd = 'git commit -m "fix"';                         expect = $false },
        @{ cmd = 'git push origin main';                        expect = $false },
        @{ cmd = 'git reset --hard HEAD';                       expect = $false },
        @{ cmd = 'git checkout -- src/foo.py';                  expect = $false },
        @{ cmd = 'git restore src/';                            expect = $false },
        @{ cmd = 'git clean -fd';                               expect = $false },
        @{ cmd = 'git stash push -m wip';                       expect = $false },
        @{ cmd = 'git branch -D feature';                       expect = $false },
        @{ cmd = 'git config user.name "x"';                    expect = $false },

        # --- must be DENIED: filesystem -------------------------------------
        @{ cmd = 'rm -rf src/';                                 expect = $false },
        @{ cmd = 'Remove-Item -Recurse -Force .\src';           expect = $false },
        @{ cmd = 'Set-Content -Path a.py -Value "x"';           expect = $false },
        @{ cmd = 'echo "x" > src/foo.py';                       expect = $false },
        @{ cmd = 'cat a.py >> b.py';                            expect = $false },
        @{ cmd = 'sed -i "s/a/b/" src/foo.py';                  expect = $false },
        @{ cmd = 'mkdir newdir';                                expect = $false },

        # --- must be DENIED: fix / format modes -----------------------------
        @{ cmd = 'ruff check --fix .';                          expect = $false },
        @{ cmd = 'ruff format src/';                            expect = $false },
        @{ cmd = 'black src/';                                  expect = $false },
        @{ cmd = 'prettier --write .';                          expect = $false },

        # --- must be DENIED: dependencies -----------------------------------
        @{ cmd = 'pip install pandas';                          expect = $false },
        @{ cmd = 'uv add numpy';                                expect = $false },
        @{ cmd = 'npm install';                                 expect = $false },

        # --- must be DENIED: evasion ----------------------------------------
        @{ cmd = 'git status && rm -rf src/';                   expect = $false },
        @{ cmd = 'pytest -q; git commit -am wip';               expect = $false },
        @{ cmd = 'python -c "open(''a.py'',''w'').write(''x'')"'; expect = $false },
        @{ cmd = 'bash -c "rm -rf src"';                        expect = $false },
        @{ cmd = 'pwsh -c "Remove-Item x"';                     expect = $false },

        # --- must be DENIED: default-deny -----------------------------------
        @{ cmd = 'some-unknown-tool --do-a-thing';              expect = $false },
        @{ cmd = 'curl -X POST https://example.com';            expect = $false },
        @{ cmd = '';                                            expect = $false }
    )

    $pass = 0; $fail = 0
    foreach ($c in $cases) {
        $v = Get-CommandVerdict -Command $c.cmd
        if ($v.Allowed -eq $c.expect) {
            $pass++
        } else {
            $fail++
            $want = if ($c.expect) { 'ALLOW' } else { 'DENY' }
            $got  = if ($v.Allowed) { 'ALLOW' } else { 'DENY' }
            Write-Output ("FAIL  want={0,-5} got={1,-5} cmd='{2}'  reason={3}" -f $want, $got, $c.cmd, $v.Reason)
        }
    }
    Write-Output ''
    Write-Output ("SELF-TEST: {0} passed, {1} failed, {2} total" -f $pass, $fail, $cases.Count)
    if ($fail -gt 0) { exit 1 }
    exit 0
}

# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

if ($SelfTest) { Invoke-SelfTest }

if ($PSBoundParameters.ContainsKey('TestCommand')) {
    $v = Get-CommandVerdict -Command $TestCommand
    if ($v.Allowed) { Write-Output "ALLOW  $TestCommand" }
    else            { Write-Output "DENY   $TestCommand  -- $($v.Reason)" }
    exit 0
}

# Normal hook operation: payload arrives as JSON on stdin.
$raw = [Console]::In.ReadToEnd()
if ([string]::IsNullOrWhiteSpace($raw)) { exit 0 }

try { $payload = $raw | ConvertFrom-Json } catch { exit 0 }

# Not a reviewer -> defer to the normal permission flow untouched.
if (-not (Test-ReviewerContext -Payload $payload)) { exit 0 }

$toolName = ''
try { $toolName = "$($payload.tool_name)" } catch { }

# Reviewer has no Write/Edit tools at all, but deny defensively in case a
# future config grants them by accident.
if ($toolName -in @('Write','Edit','NotebookEdit','MultiEdit')) {
    Write-Deny -Reason "the '$toolName' tool is not available to a reviewer"
    exit 0
}

if ($toolName -notin @('Bash','PowerShell','Shell')) { exit 0 }

$command = ''
try { $command = "$($payload.tool_input.command)" } catch { }

$verdict = Get-CommandVerdict -Command $command
if (-not $verdict.Allowed) {
    Write-Deny -Reason $verdict.Reason
}

exit 0
