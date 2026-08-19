# TARGET_PROBLEMS.md — Recurring Professional Problems

**Project:** Portfolio Decision Engine (proof-of-work)
**Research date:** 2026-08-18
**Input:** `research/TARGET_ROLES.md` — 15 profiled roles + ~30 corroborating postings, spanning **20 independent organizations**.
**Rule observed:** technologies are translated into problems and workflows. **No product features are proposed in this document.**

---

## 0. How recurrence was counted

A problem "recurs" when **independent organizations** name it — not when multiple postings at one employer name it. This matters because CC&L alone accounts for 7 retrieved postings, and counting postings rather than organizations would let a single employer manufacture false consensus.

Organizations in the evidence base (20): Connor Clark & Lunn · BCI · Nicola Wealth · Canaccord Genuity · Leith Wheeler · FNZ · QuoteMedia · Central 1 · CPP Investments · Ontario Teachers' Pension Plan · OMERS · PSP Investments · IMCO · HOOPP · BMO · Broadridge · d1g1t · Croesus · Conquest Planning · plus non-Canadian context (Addepar, Clearwater, Enfusion, Arcesium, FactSet, MSCI, BlackRock).

**Confidence tags:** as defined in RESEARCH_PLAN.md — VERIFIED / EVIDENCE / INFERENCE / ASSUMPTION / RECOMMENDATION.

---

## 1. The five recurring problems

Ranked by independent-organization recurrence, then by proximity to the four target personas.

---

### PROBLEM 1 — Research code has to become a reliable, monitored, daily production process
**Independent organizations naming it: 7** — CC&L, OMERS, PSP, BCI, CPP Investments, BMO, Broadridge
**Persona weight:** primarily investment-technology / software engineering (40%); secondarily quant research (30%)
**Confidence: VERIFIED**

**What the problem is, in practitioners' words.** An investment idea that works in a notebook is worth nothing until it runs every day, on a deadline, against real data, and tells someone when it fails.

> "Convert research code into streamlined, deployable production code that includes robust data pipelines" — OMERS, Portfolio Analytics

> "Design, implement and test production processes to run the alpha and risk, portfolio optimization and market implementation processes." — CC&L, Reliability Engineering

> "Run and monitor daily risk analytics production processes - ensuring risk exposures, sensitivities, stress metrics, and decompositions are produced accurately." — PSP, Risk Analytics

> "Proven history of personally writing and shipping production-grade financial models and analytical tools" — BCI, Principal Financial Engineering

**Sub-problems that recur.**
- Production health monitoring and timely response to breaks (CC&L, PSP, CPP, HOOPP — the last two include on-call rotations).
- Root-cause analysis owned by the builder, not handed to a separate ops team (CPP, CC&L, HOOPP).
- Reproducibility and release discipline — CI/CD, peer review, automated testing named as *investment* controls, not IT hygiene (BCI, OTPP, IMCO, Croesus).
- Run-speed and computational bottlenecks, because the process has a market deadline (CC&L).

**What skill implementing it proves.** That the builder distinguishes "it computed the right answer once" from "it will keep computing the right answer, and will say so when it can't." This is the single most repeated demand in the entire evidence base.

**Relationship to the current working hypothesis.** ⚠️ **The hypothesis is silent on this.** "Portfolio input → diagnose → constrain → optimize → compare → stress-test → explain" describes a single analytical pass, not a repeatable process. This is the highest-recurrence problem found and the hypothesis does not currently address it.

---

### PROBLEM 2 — Data quality is an investment-correctness problem, not an IT problem
**Independent organizations naming it: 8** — CC&L, PSP, CPP Investments, BMO, Nicola Wealth, Central 1, BCI, IMCO
**Persona weight:** investment-technology (40%) and quant/portfolio analytics (30%) roughly equally
**Confidence: VERIFIED**

**What the problem is.** Vendor data arrives broken, securities fail to match across systems, and the same figure computed two ways disagrees — and the portfolio still trades. Validation is framed as protecting the *investment decision*, not as data hygiene.

> "Assess and evaluate data quality of production processes." / "Respond to and mitigate vendor data issues effectively in a production setting." / "Design and test data loaders and security matching processes and specifications." — CC&L, Reliability Engineering

> "Investigate and reconcile performance-related discrepancies using multiple data sources." — Nicola Wealth, Senior Portfolio Performance Analyst

> "Investigate and resolve production issues including data breaks and pipeline failures." — PSP, Risk Analytics

> "Implement data quality monitoring systems" — BMO, Quantitative Developer

> "strategy-neutral, enriched, and centrally governed data products" / data lineage — CPP Investments, Data Platforms

**Sub-problems that recur.**
- **Reconciliation and breaks** appear at 6 independent organizations (Nicola, Leith Wheeler, PSP, BCI, HOOPP, FNZ) — daily trade reconciliation, failed trades, settlement discrepancies, security master maintenance, corporate actions.
- **Lineage and governance** — knowing where a number came from (CPP, Central 1, IMCO, BCI).
- **Defensibility against an external standard** — Nicola names **GIPS** and **CRM2**; BCI names model risk; the point is that "right" has an external referee.

**What skill implementing it proves.** That the builder treats inputs as adversarial. **INFERENCE:** this is also the cheapest place to demonstrate seniority, because most candidate projects assume clean data and therefore silently signal inexperience.

**Relationship to the current working hypothesis.** ⚠️ **The hypothesis is silent on this too.** "Portfolio input" assumes the input is fine.

---

### PROBLEM 3 — Portfolio construction under real constraints, risk models, and transaction costs
**Independent organizations naming it: 6** — CC&L, BCI, d1g1t, PSP, Nicola Wealth, plus vendor corroboration (Addepar has a "Portfolio Construction" engineering team; Arcesium names portfolio construction and position keeping)
**Persona weight:** quant research / portfolio analytics (30%) and portfolio manager (20%)
**Confidence: VERIFIED**

**What the problem is.** Optimization in practice is not "find the efficient frontier." It is producing a portfolio that respects mandate guidelines, uses a real risk model, and accounts for the cost of getting there — and then monitoring that it *stays* compliant.

> "You will possess an understanding of the key drivers of equity portfolio construction, including equity forecasts, risk management, and transaction cost management." — CC&L, Portfolio Research

> "Domain expertise – You have a foundational understanding of optimization theory, factor investing, portfolio risk management, and transaction cost management." — CC&L, Portfolio Research

> "Contributes to portfolio construction research using risk models, transaction cost models, and optimization techniques" — BCI, Associate Quantitative Equity

> "Portfolio oversight – Monitor portfolio characteristics and ensure consistency [with investment strategy and guidelines]" — CC&L, Portfolio Research

BCI's preferred qualifications name **"equity risk models and convex portfolio optimization"** explicitly.

**Sub-problems that recur.**
- Constraints as an ongoing *compliance-monitoring* concern, not just an optimizer input (CC&L portfolio oversight; BCI portfolio compliance; PSP mandates).
- Transaction costs as a first-class term that changes the answer (CC&L ×2, BCI).
- Rebalancing as a recurring operational event (BCI, Nicola ×2, Croesus — whose product literally includes "portfolio rebalancing tools").

**What skill implementing it proves.** That the builder knows the textbook answer is not the professional answer — and can say precisely why.

**Relationship to the current working hypothesis.** ✅ **Strongly aligned.** "Set practical constraints → optimize" maps directly. **However** — see §3 on differentiation risk.

---

### PROBLEM 4 — Explaining what changed and why: attribution, decomposition, and communication to decision-makers
**Independent organizations naming it: 7** — CC&L, BCI, PSP, Nicola Wealth, d1g1t, OMERS, CPP Investments
**Persona weight:** spans all four personas — the only problem in this set that does
**Confidence: VERIFIED**

**What the problem is.** Producing a number is half the job. The other half is decomposing it into parts a human can act on, and delivering that to someone who will not read code.

> "Performance analysis – Conduct in-depth portfolio performance attribution to support decision making, performance evaluation, idea generation, and client understanding." — CC&L, Portfolio Research

> "Effectively communicate real-time production issues to portfolio managers, traders and researchers." — CC&L, Reliability Engineering

> "ensuring risk exposures, sensitivities, stress metrics, and **decompositions** are produced accurately" — PSP, Risk Analytics

> "Conduct and validate fund performance calculations and attribution analyses... adherence to standards such as GIPS and CRM2." — Nicola Wealth

> "Experience with performance measurement methodologies and attribution models." — Nicola Wealth, Private Capital Middle Office

> "elevate the quality of their advice and **demonstrate its value to clients**" — d1g1t (the product's stated value proposition *is* explanation)

OMERS explicitly requires communicating technical subjects to portfolio managers. BCI's Associate role names "risk and performance attribution analysis."

**Sub-problems that recur.**
- Attribution across two dimensions: performance attribution (why did we earn this?) and risk attribution/decomposition (where is this risk coming from?). Both named at CC&L, BCI and PSP.
- Client-facing legibility as a *product requirement* (CC&L says "client understanding"; d1g1t says "demonstrate its value"; Nicola's GIPS/CRM2 obligations are client-disclosure regimes).
- Translation between investment stakeholders and engineering — see §2.

**What skill implementing it proves.** That the builder can close the loop from computation to decision. **INFERENCE:** this is the highest-leverage problem for this project specifically, because it is the only one that all four target personas care about *and* the only one whose demonstration is directly visible in a 60-second skim.

**Relationship to the current working hypothesis.** ✅ **Strongly aligned.** "Compare current vs proposed → explain what changed" maps directly, and the market language for it is *attribution* and *decomposition*.

---

### PROBLEM 5 — Scenario, stress and what-if analysis as decision support at the total-portfolio level
**Independent organizations naming it: 7** — OTPP, PSP, BCI, CPP Investments, Nicola Wealth, Clearwater Analytics, BlackRock
**Persona weight:** portfolio manager / decision-maker (20%) and investment-technology (40%)
**Confidence: VERIFIED**

**What the problem is.** Decision-makers want to ask "what happens to the whole portfolio if X?" and get a comparable, trustworthy answer. At institutional scale this is a named *platform*, not a feature.

> "SWIFT (Strategy What-If Tool) is a platform used to simulate market scenarios and assess their impact on the total fund." — OTPP, Solution Architect

> "risk exposures, sensitivities, **stress metrics**, and decompositions" — PSP, Risk Analytics

> "automated risk analytics platforms... that provide real-time insights into investment risks" (concentration risk) — BCI, Risk Analytics Solutions

> "credit scenario analysis" — Nicola Wealth, Portfolio Analytics and Reporting

Clearwater's Trading & Risk Management Systems team names **VaR, PFE, XVA and Greeks** explicitly. BlackRock markets stress testing and scenario analysis as headline Aladdin capabilities. CPP has an entire "Risk & Total Fund Management Technology" function; PSP has "Total Fund Solutions."

**Sub-problems that recur.**
- Total-portfolio (not per-holding) impact assessment (OTPP, CPP, PSP).
- Concentration and exposure analysis (BCI, PSP).
- Scenarios must be *comparable* to each other and to the base case — otherwise the output is not decision-support.

**What skill implementing it proves.** That the builder can design a representation of "a scenario" and make results comparable — a modelling and interface design problem more than a math problem.

**Relationship to the current working hypothesis.** ✅ **Aligned.** "Stress-test" maps directly, and the institutional vocabulary is *scenario / what-if / total fund impact*.

---

## 2. The cross-cutting problem: translation between investment and engineering

**Independent organizations naming it: 8** — CC&L, OTPP, PSP, BMO, Canaccord, d1g1t, HOOPP, CPP
**Confidence: VERIFIED**

This is listed separately because it is not a feature-bearing problem — it is *the positioning claim this entire project exists to prove*, and the market states it explicitly and repeatedly.

> "Act as a conduit between our application development teams, and IT, network security, and other stakeholders to align priorities and **translate business requirements into technical designs**." — CC&L, Infrastructure Software Engineer

> "Translate analytical requirements into clear specifications, validation criteria, and implementable solutions." — PSP, Risk Analytics

> "You will work with various teams across Technology, Investment Risk and Finance to review business requirements and design and lead the development of solutions." — OTPP, SWIFT

> "Partner with advisors, operations, and compliance to surface, prioritize, and scope practical AI use cases with clear business value." — Canaccord Genuity

> "the primary escalation point for complex client, **modelling and workflow** challenges" — d1g1t

> "Collaborate across back, mid, and front office to co-create solutions" — HOOPP

**Supporting VERIFIED evidence on scarcity.** Clearwater states financial-services experience is "optional" and d1g1t's Integrations role treats finance as a bonus — pure engineering roles do not require the domain. Meanwhile d1g1t's *solutions* role, Arcesium's PM roles (8+ years OMS/PMS), and Conquest's Product Owner role (QFA/CFP credential mandatory) demand the domain hard and are not primarily engineering roles.

**INFERENCE.** The market largely hires these as *two different people*. A candidate credibly demonstrating both is filling a gap the market currently bridges with meetings. **This is the actual thesis to prove — and it is proven by the artifact demonstrating investment judgment, not by it demonstrating that the candidate can code.**

---

## 3. Findings that should shape the MVP decision

Stated as findings, not designs. Product design remains out of scope.

**FINDING A (VERIFIED) — The hypothesis is well-aligned to three problems and blind to the two most-recurring ones.**

| Hypothesis step | Maps to | Recurrence |
|---|---|---|
| Portfolio input | — (assumes clean data) | — |
| Diagnose risk | Problem 4 / 5 (partial) | 7 / 7 orgs |
| Set practical constraints | **Problem 3** ✅ | 6 orgs |
| Optimize | **Problem 3** ✅ | 6 orgs |
| Compare current vs proposed | **Problem 4** ✅ | 7 orgs |
| Stress-test | **Problem 5** ✅ | 7 orgs |
| Explain what changed | **Problem 4** ✅ | 7 orgs |
| *(absent)* | **Problem 1 — research-to-production reliability** ❌ | **7 orgs** |
| *(absent)* | **Problem 2 — data quality / reconciliation** ❌ | **8 orgs** |

The two problems the hypothesis does not address are the two named by the most independent organizations.

**FINDING B (INFERENCE, grounded in VERIFIED landscape evidence) — the optimization core is the least differentiating part.**
PyPortfolioOpt, Riskfolio-Lib and skfolio already implement efficient frontier, max-Sharpe, min-vol, Black-Litterman and HRP as installable libraries (VERIFIED, RESEARCH_PLAN.md §3). Meanwhile CC&L's and BCI's postings do *not* ask for optimization math — they ask for optimization **under transaction costs, guidelines and risk models, wired into a monitored daily process**. The differentiation lives in the wrapper, not the solver.

**FINDING C (VERIFIED) — the stack is not the screen.**
CC&L's quantitative research and analyst postings name **zero** technologies. Python + SQL is universal and therefore differentiates nothing. A senior BCI portfolio manager's entire named stack is **Bloomberg and Excel**. Choosing an impressive stack is not a lever; demonstrating investment judgment is.

**FINDING D (VERIFIED) — the words to use.**
Vocabulary appearing verbatim across multiple independent organizations: *alpha signals · risk models · portfolio construction · convex optimization · factor investing · transaction cost models · performance attribution · risk attribution · decompositions · rebalancing · stress metrics · scenario simulation · total fund impact · mandate/investment guidelines · concentration risk · data quality · security matching · reconciliation · breaks · process orchestration · production monitoring · lineage · CI/CD · reproducibility · GIPS · CRM2 · IBOR/ABOR.*
Vocabulary that appeared in **no** BC posting retrieved: *Aladdin, Axioma, MSCI Barra, FactSet, Snowflake (BC specifically), Airflow (BC specifically).* Do not assume familiarity with these signals anything locally.

**FINDING E (INFERENCE) — geographic concentration is extreme and it is a strategic fact, not a footnote.**
Connor, Clark & Lunn has **14 simultaneously live Vancouver quant/technology postings**, all refreshed 2026-08-14, all banded $125,000–$200,000, all level-agnostic ("interns, new graduates, and experienced professionals"), all human-screened with resume + cover letter + transcript. BCI has no live investment-side quantitative posting at all right now. No Vancouver posting was found at any pure portfolio-technology vendor. **In Greater Vancouver, CC&L is not one target among many — it is the concentration of the entire local market for this profile.**

**FINDING F (ASSUMPTION, flagged) — sample bias toward retrievable ATSs.**
Greenhouse and Built In postings were retrievable; Workday-hosted postings repeatedly were not. CC&L (Greenhouse) is over-represented and RBC Global Asset Management / PH&N Vancouver (Workday) is entirely absent despite being an obvious target with a known Vancouver quantitative investments group. Recurrence counts in this document are counted by *independent organization* specifically to blunt this bias, but the bias is real and should be remembered.

---

## 4. SIGNAL SATURATION

# SIGNAL SATURATION: **YES**

**Stop condition, checked against the amended plan:**

1. ✅ **12–15 highly relevant roles analyzed** — 15 profiled in full, ~30 more retrieved as corroboration, spanning 20 independent organizations. Target met and exceeded on breadth without exceeding the timebox.
2. ✅ **The same 3–5 professional problems recur across independent organizations** — five problems each recur at **6 to 8 independent organizations**, and no problem in the top five is carried by a single employer. The last two research batches (Canada-wide institutions, and portfolio-technology vendors) surfaced **no new problem categories** — they only added organizations to the same five buckets. That is the definition of saturation: new sources are now confirming rather than informing.

**What is repeating strongly enough that further job-search research is unlikely to change the MVP decision:**

- **Production reliability and data quality are the loudest, most consistent demands in the market** (7 and 8 independent organizations), and they are stated in investment language — vendor data breaks, security matching, reconciliation, stress metrics that must be right by a deadline — not as generic DevOps. More postings will keep saying this. We already know it.
- **Constrained, cost-aware portfolio construction with attribution is the recurring *analytical* problem** (6 and 7 organizations), and every employer that names it also names the constraint/cost/guideline dimension. Nobody asks for a bare efficient frontier. More postings will not change that.
- **Explanation is a first-class deliverable, not a presentation layer** (7 organizations, and the only problem all four personas share). CC&L asks for attribution "for client understanding"; d1g1t sells "demonstrate its value to clients"; Nicola is bound by GIPS and CRM2. This is settled.
- **Scenario/what-if analysis is a named institutional platform category** (7 organizations, including OTPP's SWIFT and BlackRock's Aladdin marketing). Settled.
- **The bridge role is real, explicitly described, and structurally scarce** (8 organizations use translation language). Settled.

**What further job-search research would NOT resolve — and therefore is not worth doing now:**

Additional postings cannot tell us which of these five problems produces the strongest 60-second impression, or which is smallest to build. Those are judgment and scoping questions, answered by the next steps rather than by more sources. Per the amended plan, practitioner outreach is postponed until a thin working demo exists.

**One gap worth naming without reopening the phase:** RBC Global Asset Management / PH&N Vancouver was never retrievable. **RECOMMENDATION:** check their careers page manually — it costs ten minutes and it is the one Vancouver employer of real size that this research genuinely missed. It should not gate the MVP decision.

---

## 5. Recommended next steps (per the amended plan, not new research)

1. **Audit the existing Portfolio Analysis Tool** against Problems 1–5 — the amended plan makes this the immediate next step after target-problem analysis. It is not in the connected `Portfolio Decision Engine` folder yet; it needs to be added or pointed to.
2. **Reduced Workstream C** — one institutional risk/portfolio platform, one professional portfolio analytics platform, one credible investment-professional framework, only to check whether the proposed workflow resembles real practice. Note that partial evidence already exists in this document (OTPP SWIFT, BlackRock Aladdin, d1g1t, Croesus).
3. **Then, and only then, MVP selection** — applying the 7-question test and the 5-part 60-second comprehension test to a shortlist.

---

## Sources

All source URLs are listed inline above and enumerated in `research/TARGET_ROLES.md` §1 and Appendices A–B. Primary sources most relied upon:

- [CC&L Investment Management job board (14 live Vancouver roles)](https://job-boards.greenhouse.io/cclim)
- [CC&L — Quantitative Equity Analyst, Reliability Engineering](https://job-boards.greenhouse.io/cclim/jobs/4223780009)
- [CC&L — Quantitative Equity Portfolio Research](https://job-boards.greenhouse.io/cclim/jobs/4223860009)
- [CC&L — Quantitative Equity Developer](https://job-boards.greenhouse.io/cclim/jobs/4223796009)
- [BCI — Principal, Financial Engineering](https://builtin.com/job/principal-financial-engineering/10241074)
- [BCI — Associate, Quantitative Equity](https://builtinvancouver.org/job/associate-quantitative-equity/7348876)
- [BCI — Senior Associate Portfolio Manager, Funding](https://builtin.com/job/senior-associate-portfolio-manager-funding/7323892)
- [Nicola Wealth — Senior Portfolio Performance Analyst](https://www.theladders.com/job/senior-portfolio-performance-analyst-nicola-wealth-vancouver-bc_85369219)
- [Canaccord Genuity — AI/ML Developer, IT](https://to.indeed.com/aayyldwk7xst)
- [OTPP — Solution Architect, SWIFT](https://builtin.com/job/solution-architect-swift-strategy-what-if-tool/9642109)
- [CPP Investments — Lead Engineer, Risk & Total Fund Management Technology](https://builtin.com/job/lead-engineer-risk-total-fund-management-technology/3221696)
- [OMERS — Analyst AI/ML Engineer, Portfolio Analytics](https://builtin.com/job/analyst-ai-ml-engineer-portfolio-analytics/8220249)
- [PSP Investments — Senior Analyst, Risk Analytics](https://builtin.com/job/senior-analyst-risk-analytics/9468548)
- [d1g1t — Client Solution Lead, Financial Engineering](https://builtintoronto.com/job/client-solution-architect-wealth-management/8414510)
- [Croesus — Software Architect](https://cezanneondemand.intervieweb.it/croesus/jobs/architecte-de-logiciel-63133/en/)
- [Clearwater Analytics — SDE, Trading & Risk Management Systems](https://www.builtinnyc.com/job/software-development-engineer/8517693)
- [BlackRock — Aladdin stress testing](https://www.blackrock.com/aladdin/platforms/solutions/aladdin-wealth/insights/power-of-stress-testing)
