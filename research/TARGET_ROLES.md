# TARGET_ROLES.md — Step 1: Target Market Research

**Project:** Portfolio Decision Engine (proof-of-work)
**Research date:** 2026-08-18
**Governing constraints:** RESEARCH_PLAN.md as amended by the SPEED TO APPLICATION overrides (timebox 4–6 focused hours; stop at 12–15 roles + problem recurrence; persona weighting 40/30/20/10; source priority company > job posting > institutional doc > practitioner commentary > forums; geography Greater Vancouver > BC > Canada).

**Purpose of this document:** capture what real, retrievable roles actually ask people to *do*, so the MVP decision is grounded in professional problems rather than in what is convenient to build. **No product features are proposed here.**

---

## 0. Method, and how to trust this document

**VERIFIED** in this document means: the posting page was actually retrieved and its text read. Quotes marked with `>` are verbatim from the retrieved page.

- 15 roles are profiled in full below. A further ~30 postings were retrieved and are listed in Appendix A as corroboration only.
- Every profiled role has a source URL and a live/closed status.
- Two of the most load-bearing postings (CC&L Reliability Engineering, CC&L Portfolio Research) were re-fetched and re-verified directly, independent of the initial retrieval, because so much of the conclusion rests on them.
- Where a company could not be retrieved, it is named in Appendix B rather than silently dropped. **Notably: RBC Global Asset Management / Phillips Hager & North (Vancouver) could not be verified at all** despite being an obvious target — treat its absence as a gap in this research, not as evidence they aren't hiring.

**ASSUMPTION (stated, not verified):** that a posting's text reflects the work actually done. Postings are written to attract and to screen; they overstate glamour and understate drudgery. Treat recurrence across independent organizations — not eloquence in any single posting — as the signal.

**Persona coverage actually achieved** (target was 40/30/20/10):

| Persona | Target | Profiled | Roles |
|---|---|---|---|
| Investment-technology / software engineering | 40% | 6 (40%) | R1, R2, R3, R4, R5, R6 |
| Quantitative research / portfolio analytics | 30% | 5 (33%) | R7, R8, R9, R10, R11 |
| Portfolio manager / investment decision-maker | 20% | 3 (20%) | R12, R13, R14 |
| Recruiter / general executive | 10% | 1 (7%) | R15 + §3 screening mechanics |

**Honest note on the 10% persona:** there is no "recruiter" job posting to analyze that would tell us anything. That persona is handled two ways instead — R15 is a vendor role whose entire job is making investment analytics legible to a non-technical buyer, and §3 records the *screening mechanics* evidence found in the postings themselves.

**Geographic coverage actually achieved:** 9 of 15 profiled roles are Greater Vancouver / BC (R1, R2, R3, R4, R7, R8, R9, R12, and R15's Canadian peers), 5 are elsewhere in Canada, 1 is non-Canadian (R14, included because it is the clearest available statement of what a portfolio-management *product* role is).

---

## 1. Roles profiled

---

### R1. Connor, Clark & Lunn Investment Management — Quantitative Equity Analyst, Reliability Engineering
**Persona:** Investment-technology / software engineering
**Location:** Vancouver, BC (hybrid)
**Source:** https://job-boards.greenhouse.io/cclim/jobs/4223780009
**Status:** **LIVE.** First published 2026-04-21, updated 2026-08-14 (four days before this research). Salary $125,000–$200,000 + performance bonus. **VERIFIED by direct re-fetch.**

**What the team actually does.** The Investment Process Management (IPM) group inside the Quantitative Equities Team at a firm the posting describes as managing $111 billion.

> "The team you will be joining is our Investment Process Management (IPM) group within our Quantitative Equities Team. IPM plays a central role in building highly scalable, efficient, and robust process management systems."

> "We are dedicated to the mission-critical operation of our investment engine—a well-tuned machine responsible for generating key decisions that drive trades and investment insights. Leveraging finance skills and cutting-edge technology, we ensure data quality, continuous process improvement, and operational excellence."

**Professional problems being solved.**
- The investment process runs every day and must not silently produce a wrong number. Someone has to own that.
- Research ideas are useless until they run reliably in production against real data on a deadline.
- Vendor data arrives broken, late, or mismatched, and the portfolio still has to trade.
- When production breaks, portfolio managers and traders need to be told what broke, in their language, immediately.

**Investment concepts named.** Alpha and risk models; portfolio optimization; market implementation; daily trade generation; systematic investment insights; financial theory; corporate financial statements.

**Software/data concepts named.** Production processes; process orchestration; production health monitoring; computational bottlenecks and run speed; data quality validation of structured and unstructured sets; data loaders; security matching processes and specifications; ML operational pipelines with auditing; documentation and data scrubbing; process repos and clean code; time-critical production environments.

**Technologies explicitly named.** *None.* This posting is deliberately tool-agnostic — it screens on concepts, not stacks.

**Key workflows.** Daily production run of alpha → risk → optimization → market implementation, with health monitoring, break response, data-quality assessment, and communication out to PMs/traders/researchers. Explicit internal mobility into Research, Portfolio Construction, or Trading.

**Verbatim, the sentence that matters most:**
> "Design, implement and test production processes to run the alpha and risk, portfolio optimization and market implementation processes."

> "Assess and evaluate data quality of production processes."

> "Effectively communicate real-time production issues to portfolio managers, traders and researchers."

**What proof-of-work would plausibly demonstrate relevant capability.** Something that runs a daily investment process end-to-end and *proves it noticed when it went wrong* — visible data-quality gates, break detection, run health, and a human-readable explanation of the failure aimed at an investment person rather than an engineer. A correct-on-clean-data notebook demonstrates none of this.

---

### R2. Connor, Clark & Lunn Investment Management — Quantitative Equity Developer
**Persona:** Investment-technology / software engineering
**Location:** Vancouver, BC (hybrid)
**Source:** https://job-boards.greenhouse.io/cclim/jobs/4223796009
**Status:** **LIVE.** First published 2026-04-21, updated 2026-08-14. $125,000–$200,000 + bonus.

**What the team actually does.**
> "a special software team embedded in a top performing quantitative equity fund that manages over $111 billion in financial assets."

> "Developers play an essential role through innovative technologies: machine learning, cloud computing, optimization engines, non-traditional high-performance databases, custom applications and data visualization. You own the entire software life cycle."

**Professional problems being solved.** Investment decisions are made *by* software here, so the software's correctness is the investment product. Developers must analyze financial problems alongside PMs and researchers, then design and ship the solution and keep it running.

**Investment concepts named.** Programmed/systematic investment strategies; investment systems; optimization engines.

**Software/data concepts named.** Full software life cycle ownership; machine learning; cloud computing; non-traditional high-performance databases; custom applications; data visualization.

**Technologies explicitly named.** **Kdb+/Q, Python, R, Java, C#, Spark.**

**Key workflows.** Collaborate with PMs/analysts/researchers to analyze a financial problem → design → plan → implement → support and enhance the running investment system.

> "This is a fantastic opportunity in the exciting intersection of finance and technology where investment decisions are made using technology."

> "Interest in Investment Management – this is key. Your interest will help you learn about our complex domain."

**What proof-of-work would plausibly demonstrate relevant capability.** Evidence that the candidate can take an investment problem stated in investment language and return a system — not a script — with the domain reasoning legible in the code and docs. Note that they explicitly say language knowledge "is not required"; the differentiator they screen for is domain interest plus engineering judgment.

---

### R3. British Columbia Investment Management Corporation (BCI) — Principal, Financial Engineering
**Persona:** Investment-technology / software engineering (hands-on leadership)
**Location:** Victoria, BC (in-office)
**Source:** https://builtin.com/job/principal-financial-engineering/10241074
**Status:** Posted ~2026-07-30, stated close date **2026-08-11** — just closed at time of research. CAD $135,000–$160,000. BCI states $313.7B gross AUM as of 2026-03-31.

**What the team actually does.** The Financial Engineering branch sits inside **Investment Operations — deliberately separate from BCI's Technology department** — and owns model development, analytical platforms, and deployment pipelines. The posting stresses "remaining an active technical contributor" despite being a people-leader role.

**Professional problems being solved.**
- Financial models that matter (valuation, hedging, liquidity) must be production software, not spreadsheets — with review, testing, and release discipline.
- Model risk and technical risk are named as the same person's responsibility.
- Reconciliation, cash exposure, and client-facing portals are named as *strategic programmes*, i.e. this is where the institutional money and attention go.

**Investment concepts named.** Derivatives valuation (OTC and exchange-traded); FX hedging; fixed income; cash liquidity forecasting; securities lending; collateral management; trade lifecycle management; cash exposure modelling; reconciliation; **model risk**.

**Software/data concepts named.** Production-grade code; peer code review; CI/CD pipeline strategy; containerisation; release management; automated testing; documentation; microservices; data integration; API design; enterprise integration patterns; iPaaS; **data quality frameworks**; version control.

**Technologies explicitly named.** R, Python, SQL, MongoDB / MongoDB Atlas, Git, Bitbucket, Docker, AWS, Posit Connect, Jupyter Notebooks, **Bloomberg AIM, BQUANT, ICE Data Services, TriOptima, MarkitWire**, MuleSoft.

**Key workflows.** Model development in R/Python → peer review → CI/CD → deployment to Posit Connect / Docker / MongoDB Atlas → operational and data-quality monitoring → model and technical risk mitigation.

> "Proven history of personally writing and shipping production-grade financial models and analytical tools"

> "Actively develops, validates, and maintains financial models in R and/or Python covering derivatives valuation, FX hedging, cash liquidity forecasting, securities lending, and collateral management"

**What proof-of-work would plausibly demonstrate relevant capability.** A financial model shipped *as engineered software* — tests, review-ready structure, reproducible deployment, documented assumptions — where the engineering rigour is visible and is presented as risk control rather than as craftsmanship.

---

### R4. Canaccord Genuity Corp. — AI/ML Developer, IT
**Persona:** Investment-technology / software engineering
**Location:** Vancouver, BC (hybrid)
**Source:** https://to.indeed.com/aayyldwk7xst (ATS: https://cgf.wd10.myworkdayjobs.com/CG)
**Status:** **LIVE.** Posted 2026-07-10. $110,000–$125,000.

**What the team actually does.**
> "Our Canadian operation, Canaccord Genuity Corp., is investing in AI-powered tools to support our advisors, operations, and clients. This is a senior, hands-on role for a developer who will help shape our AI strategy and build the first generation of these tools on our existing technology platform."

**Professional problems being solved.** Advisor and operations workflows are manual and document-heavy; the firm wants AI leverage on them *inside* a regulated environment where governance failure is the real risk, not model quality.

**Investment/domain concepts named.** Wealth management and capital markets; advisor and operations workflows; regulated financial-services environment; compliance and risk functions; regulatory requirements.

**Software/data concepts named.** RAG; prompt engineering; fine-tuning with attention to "overfitting and data leakage"; vector search; function calling/agents; model evaluation; REST API design; CI/CD; PII protection; data residency; access control; identity flows; **audit logging**; production monitoring; cost control; build-vs-buy vendor assessment.

**Technologies explicitly named.** .NET, .NET Framework, C#, Python, Microsoft Azure (App Services, Microsoft Foundry, Azure Functions, Service Bus, Key Vault), Azure DevOps, Git.

> "Implement AI within a strong data-governance framework: PII protection, data residency, access control, identity flows, and audit logging."

> "Partner with advisors, operations, and compliance to surface, prioritize, and scope practical AI use cases with clear business value."

**What proof-of-work would plausibly demonstrate relevant capability.** Anything showing that the builder thinks about auditability and governance as *first-class product requirements* — traceable outputs, logged decisions, explicit data handling — rather than bolting them on. Also: evidence of scoping a use case with a business owner, not just implementing one.

---

### R5. Ontario Teachers' Pension Plan — Solution Architect, SWIFT (Strategy What-If Tool)
**Persona:** Investment-technology / software engineering
**Location:** Toronto, ON
**Source:** https://builtin.com/job/solution-architect-swift-strategy-what-if-tool/9642109
**Status:** Recently active; appeared on OTPP's live company board tagged "Posted 23 Days Ago," while the individual page carries a July 2026 removal notice. **Treat as recent, possibly reposted.**

**What the team actually does — this is the single clearest statement found of the scenario-analysis problem as an institutional product:**
> "SWIFT (Strategy What-If Tool) is a platform used to simulate market scenarios and assess their impact on the total fund."

> "You will work with various teams across Technology, Investment Risk and Finance to review business requirements and design and lead the development of solutions."

**Professional problems being solved.** Decision-makers need to ask "what happens to the whole fund if X?" and get an answer they can act on. Building that requires translating investment-risk requirements into architecture, data models, and standards across multiple development teams.

**Investment concepts named.** Market scenario simulation; total fund impact assessment; investment decision support; capital markets.

**Software/data concepts named.** Service-oriented architecture; domain-driven design; logical and physical data models; data access layer design; data integration patterns; DevOps; CI/CD pipelines; design and code reviews; quality metrics monitoring.

**Technologies explicitly named.** .NET, C#, Python, DBT, SSIS, ActiveMQ, Docker, Kubernetes, Azure (AKS, Azure Redis), Oracle, MS SQL Server, PostgreSQL, Snowflake, GitHub, Jenkins, Nexus.

**Key workflows.** Business requirement from Investment Risk/Finance → technical architecture and data model → development across teams against shared standards → review and quality metrics.

**What proof-of-work would plausibly demonstrate relevant capability.** A scenario/what-if capability where the *design* is the demonstrated skill — how scenarios are represented, how results are made comparable, how the model handles the total-portfolio view — not just the presence of a stress-test button.

---

### R6. CPP Investments — Lead Engineer, Risk & Total Fund Management Technology
**Persona:** Investment-technology / software engineering
**Location:** Toronto, ON
**Source:** https://builtin.com/job/lead-engineer-risk-total-fund-management-technology/3221696
**Status:** **LIVE** at time of research (posted ~2 days prior). Fund described as $500B+.

**What the team actually does.** Reports to the Director of Risk & Total Fund Management Technology; builds and supports technology for Risk and Total Fund Management, working with Finance and Operations in agile.

**Professional problems being solved.** Risk and total-fund technology must serve trade activity directly; the same team that builds it resolves its production issues and does root-cause analysis.

**Investment concepts named.** Public equity, private equity, real estate, infrastructure, fixed income; trade activities; investment operations; total fund management.

**Software/data concepts named.** Full SDLC from analysis through testing; resilient scalable design; prototyping with user feedback loops; Infrastructure as Code; DevOps; system integration and testing; production support; root cause analysis.

**Technologies explicitly named.** Python; AWS (Lambda, API Gateway, S3, DynamoDB).

> "see firsthand how your software is impacting trade activities and delivering long-term value"

**What proof-of-work would plausibly demonstrate relevant capability.** A system where the builder clearly owns the consequences of it running — operability, failure modes, and support burden treated as design inputs.

---

### R7. Connor, Clark & Lunn Investment Management — Quantitative Equity Portfolio Research
**Persona:** Quantitative research / portfolio analytics
**Location:** Vancouver, BC (hybrid)
**Source:** https://job-boards.greenhouse.io/cclim/jobs/4223860009
**Status:** **LIVE.** First published 2026-04-21, updated 2026-08-14. $125,000–$200,000 + bonus. **VERIFIED by direct re-fetch.**

**What the team actually does.** The Portfolio Construction group — "responsible for the construction of optimal portfolios and desired trades for those portfolios."

**Professional problems being solved.** This is the closest posting found to the project's working hypothesis. It is *specifically about constrained, cost-aware portfolio construction and explaining the result*:
- Improve an in-house optimization framework that drives daily investment decisions.
- Keep portfolios consistent with strategy and guidelines (i.e. constraints are a monitoring problem, not just an optimizer input).
- Explain performance through attribution — to support decisions, evaluate performance, generate ideas, **and for client understanding**.
- Improve the research infrastructure and workflow that the optimization R&D itself runs on.

**Investment concepts named.** Portfolio optimization; optimization theory; **factor investing**; portfolio risk management; **transaction cost management**; equity forecasts; performance attribution; investment guidelines; trade generation.

**Software/data concepts named.** In-house optimization framework; research infrastructure; workflow processes; empirical validation.

**Technologies explicitly named.** *None.*

> "You will be contributing to the ongoing advancement of our in-house equity portfolio optimization framework that directly drives our daily investment decisions... You will possess an understanding of the key drivers of equity portfolio construction, including equity forecasts, risk management, and transaction cost management."

> "Domain expertise – You have a foundational understanding of optimization theory, factor investing, portfolio risk management, and transaction cost management."

> "Performance analysis – Conduct in-depth portfolio performance attribution to support decision making, performance evaluation, idea generation, and client understanding."

> "Research infrastructure improvements – Identify, propose and collaborate on enhancements to the research infrastructure and workflow processes underlying the portfolio optimization research and development efforts."

**What proof-of-work would plausibly demonstrate relevant capability.** Optimization treated as an *applied* problem — constraints that reflect real mandates, transaction costs that change the answer, and attribution that explains why the new portfolio differs from the old one in language a client could follow. The bare efficient frontier is explicitly not what this role is about.

---

### R8. British Columbia Investment Management Corporation (BCI) — Associate, Quantitative Equity
**Persona:** Quantitative research / portfolio analytics
**Location:** Vancouver, BC (400 Burrard St), in-office
**Source:** https://builtinvancouver.org/job/associate-quantitative-equity/7348876
**Status:** **CLOSED.** Close date 2025-11-06, removed 2025-11-07. CAD $112,000–$136,000. Profiled anyway because it is the only retrievable full statement of BCI's investment-side quantitative work.

**What the team actually does.** Quantitative Equity within Capital Markets & Credit Investments, described as overseeing C$165B (56% of BCI's net AUM) across Credit, Equities, Fixed Income, Derivatives and Absolute Return Strategies.

**Professional problems being solved.** The full systematic-investing loop, from signal to settled position: research alpha signals, construct portfolios under risk and cost models, run the platform that does it, attribute the results, rebalance, and keep the book clean.

**Investment concepts named.** Alpha models/signals; systematic investing; portfolio construction; **equity risk models**; **convex portfolio optimization**; **transaction cost models**; **risk attribution**; **performance attribution**; portfolio rebalancing; risk exposures; corporate actions; cash management; backtesting; ESG factor integration.

**Software/data concepts named.** Data sourcing and cleaning; empirical research on large complex datasets; **proprietary portfolio management platform and research infrastructure**; data structures, algorithms, object-oriented design; "large codebase contribution experience in team settings"; relational and non-relational databases; daily reconciliation.

**Technologies explicitly named.** Python (strongly preferred), SQL, relational/non-relational databases; ML/deep learning and LLMs as method categories.

**Key workflows.** Idea → data sourcing/cleaning → statistical analysis → backtesting → interpretation and presentation → production deployment on the proprietary platform → risk exposure monitoring, rebalancing preparation and validation, corporate actions, daily reconciliation.

> "Contributes to portfolio construction research using risk models, transaction cost models, and optimization techniques"

> "Proficiency in programming (Python strongly preferred), with solid knowledge of data structures, algorithms, and object-oriented design"

**What proof-of-work would plausibly demonstrate relevant capability.** The same loop, honestly sized: a signal, a constrained optimization using a risk model and cost model, an attributed comparison of before and after, and evidence the builder understands that rebalancing and reconciliation are part of the job rather than an afterthought.

---

### R9. Nicola Wealth — Senior Portfolio Performance Analyst
**Persona:** Quantitative research / portfolio analytics (wealth-management side)
**Location:** Vancouver, BC (hybrid; Toronto alternate)
**Source:** https://www.theladders.com/job/senior-portfolio-performance-analyst-nicola-wealth-vancouver-bc_85369219 · mirror https://www.glassdoor.ca/job-listing/senior-portfolio-performance-analyst-nicola-wealth-JV_IC2278756_KO0,36_KE37,50.htm?jl=1010009186853
**Status:** **CLOSED** (expired 2026-01-24). $80,000–$100,000 + bonus. Reports to Head of Asset Management Operations.

**What the team actually does.** Supports Nicola's investment platform through fund performance measurement, attribution, and reporting.

**Professional problems being solved.** This is the most concrete "the numbers must be right and defensible" posting in the set:
- Performance numbers must satisfy external standards (**GIPS**, **CRM2**), not just look plausible.
- The same figure computed from different source systems disagrees, and someone must find out why.
- Daily trade reconciliation and failed-trade resolution.
- Reporting is manual and wants automating.

**Investment concepts named.** Fund performance measurement; **performance attribution**; **GIPS**; **CRM2**; trade reconciliation; failed trades; fund reporting; audit readiness.

**Software/data concepts named.** Reporting automation; data integrity and validation; multi-source reconciliation; downstream reporting datasets; documentation for audit.

**Technologies explicitly named.** VBA (with assessment), Excel, SQL, Power BI, Tableau, SSRS, Crystal Reports, **SimCorp**, **Morningstar Direct**. CFA or CIPM an asset.

> "Conduct and validate fund performance calculations and attribution analyses... ensuring accuracy and adherence to standards such as GIPS and CRM2."

> "Investigate and reconcile performance-related discrepancies using multiple data sources."

**What proof-of-work would plausibly demonstrate relevant capability.** Numbers that are *defensible*: a stated methodology, a validation path, and a visible answer to "why does this figure differ from that one?" The engineering skill on display would be turning a manual, spreadsheet-shaped process into something reproducible and checkable.

---

### R10. OMERS — Analyst, AI/ML Engineer, Portfolio Analytics
**Persona:** Quantitative research / portfolio analytics
**Location:** Toronto, ON
**Source:** https://builtin.com/job/analyst-ai-ml-engineer-portfolio-analytics/8220249
**Status:** **CLOSED** (removed 2026-02-04).

**What the team actually does.**
> "OMERS Total Portfolio Management manages the public markets investment portfolio consisting of fixed income and equities, including global public equities, intellectual property and structured investments."

**Professional problems being solved.** Stated with unusual bluntness — the job is the research-to-production gap, plus explaining the result to portfolio managers.

**Investment concepts named.** Fixed income (government bonds, inflation-linked bonds); public and private credit; global public equities; intellectual property investments; structured investments; total portfolio management.

**Software/data concepts named.** ML frameworks and model evaluation; data preprocessing and quality assurance; robust data pipelines; end-to-end analytics production cycles; version control; big data; NLP/generative models.

**Technologies explicitly named.** Python, SQL, C++, TensorFlow, PyTorch, XGBoost, Scikit-learn, GitHub; AWS/Azure/GCP.

> "Convert research code into streamlined, deployable production code that includes robust data pipelines"

> Communicate technical subjects to portfolio managers.

**What proof-of-work would plausibly demonstrate relevant capability.** A visible seam between "research" and "production" in the same repository — and an artifact that explains a technical result to a portfolio manager without requiring them to read code.

---

### R11. PSP Investments — Senior Analyst, Risk Analytics
**Persona:** Quantitative research / portfolio analytics
**Location:** Montréal, QC
**Source:** https://builtin.com/job/senior-analyst-risk-analytics/9468548
**Status:** **CLOSED** (removed 2026-07-31 — very recent).

**What the team actually does.**
> "The Risk Analytics team is responsible for producing advanced analytics and providing quantitative insight to support valuation, pricing, and risk assessment activities across Public Markets portfolios."

**Professional problems being solved.** Risk numbers are a *daily production deliverable* with a deadline, and the same person who computes them fixes the pipeline when it breaks and documents why the methodology is what it is.

**Investment concepts named.** Valuation; pricing; **risk exposures, sensitivities, stress metrics, and decompositions**; portfolio risk; fair market valuation.

**Software/data concepts named.** Production monitoring; data quality; pipeline maintenance; large-scale datasets; validation criteria; documentation of methodological decisions and remediation steps; AI-assisted development tools.

**Technologies explicitly named.** Python, SQL, Snowflake, Power BI, Databricks.

> "Run and monitor daily risk analytics production processes - ensuring risk exposures, sensitivities, stress metrics, and decompositions are produced accurately."

> "Investigate and resolve production issues including data breaks and pipeline failures."

> "Translate analytical requirements into clear specifications, validation criteria, and implementable solutions."

> "Hands-on contributor within this team, combining strong operational execution with a growing financial engineering mindset."

**What proof-of-work would plausibly demonstrate relevant capability.** Risk output produced as a *dated, reproducible run* with validation criteria and a documented methodology — plus what happens when an input is bad. The word "decompositions" is doing a lot of work here: they want risk broken down into explainable parts, not a single number.

---

### R12. British Columbia Investment Management Corporation (BCI) — Senior Associate Portfolio Manager, Funding
**Persona:** Portfolio manager / investment decision-maker
**Location:** Victoria, BC (in-office)
**Source:** https://builtin.com/job/senior-associate-portfolio-manager-funding/7323892
**Status:** **CLOSED** (close date 2025-11-02, removed 2025-11-03). CAD $158,000–$183,000. 10+ years required.

**What the team actually does.** Fixed Income & FX team within Capital Markets & Credit Investments, managing roughly $85B in assets and $26B in liabilities, plus the Funding Program.

**Professional problems being solved.** Included deliberately as a **control case** — this is a senior investment decision-maker, not a technologist. What the role does *not* say is as informative as what it does.

**Investment concepts named.** Leverage funding; unsecured debt issuance; interest rate derivatives; risk parameters; portfolio liquidity; portfolio compliance monitoring; ESG integration; financial structuring.

**Software/data concepts named.** Essentially none. "Maintain spreadsheet-based monitoring tools and models."

**Technologies explicitly named.** **Bloomberg, Excel, spreadsheets.** That is the entire stack.

**Key workflows.** Analyze, value and execute funding opportunities → monitor portfolio compliance → generate trade ideas and research → build investor relations materials and present.

**What proof-of-work would plausibly demonstrate relevant capability — and the finding this role actually delivers.** A senior PM at a $313B institution works in Bloomberg and Excel, and a large share of the role is *producing materials that explain a position to other people*. **INFERENCE:** for the PM persona, a proof-of-work project earns attention through the clarity and defensibility of its output artifact, not through its stack. A PM will not be impressed that it is containerised. They will be impressed if it tells them something true about a portfolio faster than their current spreadsheet does.

---

### R13. d1g1t — Client Solution Lead, Financial Engineering
**Persona:** Portfolio manager / investment decision-maker (advisor-facing product)
**Location:** Toronto, ON (hybrid)
**Source:** https://builtintoronto.com/job/client-solution-architect-wealth-management/8414510
**Status:** **LIVE** ("Reposted 16 days ago"). $140,000–$180,000 CAD.

**What the product does.**
> "the industry's first enterprise wealth management platform powered by institutional-grade analytics and risk management tools"

...enabling firms to "elevate the quality of their advice and demonstrate its value to clients."

**Professional problems being solved.** Advisory firms cannot show clients a defensible, institutional-quality analysis of the advice they are giving. Note the framing: the product's value proposition is **demonstrating the value of advice**, i.e. explanation is the product.

**Investment concepts named.** Portfolio construction; trading workflows; performance analysis; risk management; **attribution analysis**; US RIA industry.

**Software/data concepts named.** Multi-custodian data migration; Excel/CSV mapping; systems thinking; analytics fluency.

**Technologies explicitly named.** Python, SQL, Excel/CSV, Jira, Asana, Notion. Preferred education: mathematics, quantitative finance, computer science, or engineering.

> "architecture and delivery for large, multi-custodian, implementations, from discovery through production and stabilization"

> "the primary escalation point for complex client, modelling and workflow challenges"

**What proof-of-work would plausibly demonstrate relevant capability.** Fluency in *both* directions — able to hold an investment-modelling conversation with a portfolio manager and a data-architecture conversation with an engineer, in the same afternoon. This is the closest role in the entire set to the positioning being pursued.

---

### R14. BlackRock — Aladdin Product, Associate, Portfolio Management
**Persona:** Portfolio manager / investment decision-maker (product side)
**Location:** London, England — **non-Canadian; included as the clearest available statement of the portfolio-management-product role**
**Source:** https://careers.blackrock.com/job/london/aladdin-product-associate-portfolio-management/45831/84123749808
**Status:** Retrieved; posting date 2025-08-21. Req R255650, team "Technology Product". **Caveat: the fetched page rendered an ambiguous title variant — treat the exact title as uncertain, and the content as directional.**

**What the team does.** Product management for Aladdin's Portfolio Management product suite — roadmap, adoption, release prioritisation with engineering, go-to-market, and acting as subject-matter expert in business development.

**Professional problems being solved.** Institutional portfolio management workflows are the product. The role requires "dedicated interest in understanding, detailing, and mastering related portfolio management workflows."

**Investment concepts named.** Portfolio management workflows; automation; financial markets workflows.

**Technologies explicitly named.** **None.** This is a domain/workflow role, not a technical one.

**Supporting context (VERIFIED, separate source):** BlackRock markets stress testing and scenario analysis as headline Aladdin capabilities — https://www.blackrock.com/aladdin/platforms/solutions/aladdin-wealth/insights/power-of-stress-testing and https://www.blackrock.com/aladdin/products/aladdin-risk

**What proof-of-work would plausibly demonstrate relevant capability.** Demonstrated understanding of a *workflow* rather than a calculation — that the sequence, the handoffs, and the decision points are the thing being modelled.

---

### R15. Croesus — Software Architect (and the vendor-hiring pattern)
**Persona:** Recruiter / general executive — *screening and legibility evidence*
**Location:** Laval, QC (hybrid)
**Source:** https://cezanneondemand.intervieweb.it/croesus/jobs/architecte-de-logiciel-63133/en/
**Status:** **LIVE** on Croesus's own ATS.

**What the product is.** Croesus provides wealth-management solutions including "portfolio management systems, **portfolio rebalancing tools**, and application programming interfaces (APIs)" — the incumbent system of record across much of Canadian bank/brokerage wealth.

**Why this role is in the recruiter/executive slot.** It is the clearest evidence of how portfolio-technology vendors define and screen senior technical work: 7+ years development including 3+ as architect, large-scale complex system design, and — decisively — **French is mandatory**. It is a reminder that screening filters are often non-technical and absolute.

**Investment concepts named.** Portfolio management systems; portfolio rebalancing; wealth management.

**Technologies explicitly named.** C#, TypeScript, Python, relational databases, AWS, Azure, CI/CD; microservices, modular monolith, SOA, event-driven patterns.

**What proof-of-work would plausibly demonstrate relevant capability.** For this persona the artifact's job is to survive a 60-second skim by someone who is not going to read the code. See §3.

---

## 2. Cross-role technology observations

**VERIFIED — what is named, and by whom:**

| Technology | Named by |
|---|---|
| Python | CC&L (dev roles), BCI, Canaccord, OTPP, CPP, OMERS, PSP, d1g1t, Croesus, BMO, IMCO, Clearwater |
| SQL | BCI, Nicola, OMERS, PSP, OTPP, d1g1t, BMO, IMCO, HOOPP |
| Snowflake | OTPP, PSP, IMCO, HOOPP, BMO |
| Databricks | PSP, IMCO, OTPP |
| Airflow / DBT / Prefect | CPP, OTPP, BMO, d1g1t |
| Power BI | Nicola, PSP, IMCO, BCI, OMERS, BMO |
| Docker / Kubernetes / CI-CD | BCI, OTPP, CC&L (infra), Croesus, Addepar |
| Bloomberg | BCI (AIM/BQUANT), Leith Wheeler, OMERS, HOOPP |
| SimCorp Dimension | Nicola (×2 teams), HOOPP |
| Kdb+/Q | CC&L only |
| R | BCI, BMO |
| C# / .NET | CC&L, Canaccord, OTPP, Croesus, Broadridge, BMO |

**VERIFIED negative findings — do not assume these:**
- **Aladdin, Axioma, MSCI Barra, and FactSet appear in none of the Vancouver/BC postings retrieved.** Despite being the obvious "institutional portfolio platform" names, no BC employer in this sample named them.
- **CC&L's quantitative *analyst and research* postings name zero specific technologies.** Only their engineering postings name languages. They screen on concepts.
- CC&L states explicitly that "AI is not used in the screening, assessment or selection of applications at this time" — a human reads the application.

**INFERENCE.** The stack is not the differentiator. Python + SQL is table stakes everywhere; the specific platform varies by employer and is learned on the job. What varies between candidates — and what these postings actually screen for — is whether the person understands the investment problem the software exists to solve.

---

## 3. Screening mechanics (the 10% recruiter / general-executive persona)

**VERIFIED evidence about how the artifact will actually be encountered:**

- **CC&L requires resume + cover letter + academic transcript** for every one of its 14 live Vancouver postings, and states AI is not used in screening. A human reads it, briefly.
- **CC&L's band is $125,000–$200,000 across every posting regardless of level**, and they explicitly welcome "interns, new graduates, and experienced professionals" at that same band. **INFERENCE:** level is decided by evidence, not by the posting — which raises the value of a differentiating artifact.
- **Croesus makes French mandatory**; **PSP requires English/French bilingualism** for its Product Owner role. Hard non-technical filters exist and are absolute.
- **Clearwater states financial services experience is "optional"** and d1g1t's Integrations role treats finance as a bonus — but d1g1t's *solutions* role and Arcesium's and Conquest's product roles demand the domain hard (CFP/QFA credentials, 8+ years OMS/PMS). **INFERENCE:** domain knowledge is the differentiator on the product/solutions track, and engineering is the differentiator on the engineering track. A candidate claiming to bridge both is claiming something the market does not usually get in one person — which is why it must be *shown*, not asserted.

**RECOMMENDATION (process, not product):** whatever gets built, the artifact must survive a skim by a non-technical reader who spends under a minute on it. Per the amended plan, the 60-second test is: can the viewer correctly explain (1) the problem, (2) the input, (3) what the system discovered, (4) what decision it helped make, (5) why this is more than a basic dashboard?

---

## Appendix A — Corroborating postings retrieved but not profiled

Listed to show breadth of the evidence base and to make the recurrence counts in TARGET_PROBLEMS.md auditable. All were actually retrieved.

**Greater Vancouver / BC**
- CC&L — Quantitative Equity Data Science, Vancouver, LIVE — https://job-boards.greenhouse.io/cclim/jobs/4223851009 — NER, knowledge graphs, data-quality testing, "support production deployments of your work to ensure long-term reliability"
- CC&L — Quantitative Equity Market Implementation Research, Vancouver, LIVE — https://job-boards.greenhouse.io/cclim/jobs/4247094009 — order execution, market impact minimization, hypothesis testing
- CC&L — Infrastructure Software Engineer, Vancouver, LIVE — https://job-boards.greenhouse.io/cclim/jobs/4223826009 — "translate business requirements into technical designs"; petabyte-scale storage, DevOps
- CC&L — Quantitative Equity Alpha Research, Vancouver, LIVE — https://job-boards.greenhouse.io/cclim/jobs/4223730009
- CC&L — Quantitative Equity Analyst (IPM), Vancouver, LIVE — https://job-boards.greenhouse.io/cclconfidential/jobs/4226715009
- BCI — Enterprise Architect, Victoria/Vancouver, LIVE (close 2026-08-20) — https://builtin.com/job/enterprise-architect/10471177
- BCI — Risk Analytics Solutions Co-op, Victoria, CLOSED — https://bci.wd10.myworkdayjobs.com/bci_careers/job/Victoria-BC/Risk-Analytics-Solutions-Co-op-Internship--Fall-2026---Winter-2027-_JR101491 — concentration risk, ETL, dashboards, APIs
- Nicola Wealth — Associate, Portfolio Analytics and Reporting, CLOSED — https://builtin.com/job/associate-portfolio-analytics-and-reporting/6462074 — credit scenario analysis, investment monitoring
- Nicola Wealth — Associate (Mortgages), Private Capital Middle Office, CLOSED — https://builtin.com/job/associate-mortgages-private-capital-middle-office/9149566 — "performance measurement methodologies and attribution models"
- Nicola Wealth — Portfolio Administrator, CLOSED — https://builtinvancouver.org/job/portfolio-administrator-12-month-contract/8245730
- Nicola Wealth — Wealth Planning Associate, Vancouver, LIVE — https://builtin.com/job/wealth-planning-associate-vancouver/9617574 — "portfolio reviews, rebalancing and asset allocation analysis"
- Leith Wheeler — Trade Operations Specialist, Vancouver, LIVE — https://www.leithwheeler.com/career/trade-operations-specialist-3 — trade breaks, settlement discrepancies, security master
- FNZ — Business Analyst, Capital Markets, Vancouver — https://to.indeed.com/aa84j2lszlrr — CDS/DTCC clearing and settlement
- QuoteMedia — Database Administrator, Vancouver, LIVE — https://to.indeed.com/aa9nwj7zjzmp — real-time and historical market data at scale
- Central 1 — Senior Data Engineer, Vancouver — https://to.indeed.com/aazjy8mvp89y — data quality, lineage, metadata, CI/CD

**Canada (elsewhere)**
- CPP Investments — Engineer, Public & Alternative Investments Data Platforms — https://builtin.com/job/engineer-public-alternative-investments-data-platforms/7638016 — "strategy-neutral, enriched, and centrally governed data products"; data lineage
- CPP Investments — Analyst, Quantitative Developer — https://builtin.com/job/analyst-quantitative-developer/6672916 — covenant tracking, position monitoring, RAG/LLM agents
- CPP Investments — Associate, Investment Engineering, Total Fund Management — https://builtin.com/job/associate-investment-engineering-total-fund-management/3835677 — EMS, investment performance reporting
- OTPP — Application Architect, Public Investment Platform — https://builtin.com/job/solution-architect-public-investment-platform/9642108 — "Public Investment Analytics Platform"; quantitative strategies "nice to have"
- OMERS — Technical Analyst, Data Integration & Performance Platform — https://builtin.com/job/senior-technical-analyst-data-integration-performance-platform/4599764 — names CRD (Charles River), Calypso, Eagle PACE, Bloomberg
- PSP — Product Owner, Total Fund Solutions — https://builtin.com/job/product-owner-total-fund-solutions/9566513 — strategic portfolio construction, mandates, performance calculation
- IMCO — Senior Data Engineer (Core Investment Data) — https://jobs.alooba.com/ca/job/investment-management-corporation-of-ontario-imco-senior-data-engineer-853414/
- HOOPP — Senior Business Analyst, Investment Data Operations — https://builtin.com/job/senior-business-analyst-investment-data-operations-p3/7748768 — front/mid/back office, SimCorp Dimension, on-call
- BMO — Quantitative Developer, Toronto, CLOSED — https://builtin.com/job/quantitative-developer/6332336 — "implement data quality monitoring systems"; Prefect/Airflow, Streamlit/Dash
- Broadridge — Quantitative Software Engineer (Hybrid), Toronto, CLOSED 2026-05-01 — https://builtin.com/job/quantitative-software-engineer-hybrid/7214559 — "Portfolio Risk and Valuation Modeling products"; Numerix, QuantLib, FINCAD. **The single most on-point Canadian vendor quant-dev role found — worth watching for a repost.**
- d1g1t — Software Engineer, Reports, Toronto, LIVE — https://builtintoronto.com/job/software-engineer-reports/9995403
- d1g1t — Senior Software Engineer, Integrations, Toronto, LIVE — https://ca.indeed.com/viewjob?jk=565a20a4d14ebe40 — Airflow ETL, multi-custodian
- Conquest Planning — Software Developer / Senior — https://conquestplanning.com/careers/software-developer-senior-software-developer
- Conquest Planning — Product Owner, Financial Planning (Ireland) — https://conquestplanning.com/careers/product-owner-financial-planning-ireland — domain credential (QFA/CFP) required

**Non-Canadian (context only)**
- Addepar — Staff SWE, Calculation Engines, New York — https://job-boards.greenhouse.io/addepar1/jobs/8552200002
- Addepar — Staff SWE, Portfolio Services, Poland — https://job-boards.greenhouse.io/addepar1/jobs/8511261002
- Clearwater Analytics — SDE, Trading & Risk Management Systems, New York — https://www.builtinnyc.com/job/software-development-engineer/8517693 — VaR, PFE, XVA, Greeks; "financial services experience is optional"
- Enfusion — Lead SWE, Portfolio Management System, New York — https://builtin.com/job/lead-software-engineer-portfolio-management-system-team/3322205 — IBOR/ABOR real-time book of record
- Arcesium — PM, Order & Portfolio Management System, India — https://job-boards.greenhouse.io/arcesiumllc/jobs/5104600007
- Arcesium — PM, Performance & Investor Allocations, India — https://job-boards.greenhouse.io/arcesiumllc/jobs/5035947007
- FactSet — SWE III, Portfolio Onboarding, Manila, CLOSED — https://builtin.com/job/software-engineer-portfolio-onboarding/4469456
- MSCI — Software Engineer, Mumbai, LIVE — https://careers.msci.com/job/technology/mumbai/software-engineer/2026-4992

---

## Appendix B — Could not verify (gaps in this research, stated honestly)

- **RBC Global Asset Management / Phillips, Hager & North (Vancouver)** — the most significant gap. jobs.rbc.com is a JS-rendered SPA returning no server-side listings; multiple search routes failed. Only their *team* page was retrievable, which is not a posting. **A Vancouver-based quantitative investments group at RBC GAM exists and was not sampled.**
- **PenderFund Capital Management (Vancouver)** — BambooHR board returned an empty JS shell.
- **Odlum Brown (Vancouver)** — careers page returned 403.
- **Vancity / Vancity Investment Management, BlueShore Financial, Coast Capital** — only company landing pages retrievable.
- **Global Relay, Zafin, Mogo (Vancouver fintech)** — no retrievable postings.
- **Canaccord Genuity BI Developer (JR100322)** — title and ATS host confirmed, body not retrievable (Workday JS + 403 on the CXS endpoint). Nothing attributed to it.
- **AIMCo, Fiera Capital, Mackenzie, CI GAM, Purpose, Wealthsimple, TD Asset Management** — no retrievable postings combining investment domain with engineering.
- **SS&C, SimCorp/Axioma, Morningstar Canada, MSCI Canada, FNZ Vancouver** — no retrievable postings.

**ASSUMPTION carried forward:** that the retrievable sample is not systematically biased. It probably *is* biased toward employers who post on Greenhouse and Built In and away from those on Workday, which blocked retrieval repeatedly. Since CC&L (Greenhouse) is over-represented and RBC GAM (Workday) is entirely absent, treat single-employer patterns with caution and cross-employer patterns as the real signal. This is precisely why TARGET_PROBLEMS.md counts *independent organizations* rather than postings.
