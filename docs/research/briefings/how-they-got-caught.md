# The company is rarely the one that notices

PUBLISHED 2026-12-03 · AS OF 2026-12-03 CORPUS PULL (10,677 documents; 1,485 verdict-true cases: 119 adjudicated/admitted, 1,362 alleged, 4 reported/unclear; the adjudicated-only comparison slice is those 119)

Question: Who noticed first: colleague, audit, forensic exam, monitoring alert, customer — and what that says about where detection budget goes.

The measure here is the enricher's free-text answer to "how did this come to light", sorted into authored families by pattern match. Six in ten cases give an answer the families cannot sort, and a further eight percent give none. The findings below describe the 465 cases that do sort. That is a minority of the record, and the Limits section says what that costs.

## Bottom line

Where the record says who noticed first, it was usually someone outside the company. Of the 465 classifiable cases, 166 came to light through law enforcement or a regulator, 88 through a customer, partner or competitor, and 15 through a public leak: 269 in all, against 183 found by the company's own means (a forensic exam after departure 98, an audit or log review 53, a colleague or manager 17, a monitoring or data-loss-prevention alert 15). Thirteen insiders told on themselves. A monitoring alert is the first signal in 15 of 1,485 cases, and a named tool is credited with the catch in 4. The practical point for a security, HR or legal reader is that the detection budget the record rewards is not the alerting budget. It is the people and process budget: a forensic review at every departure, an audit that reconciles money and access, and a route for customers and colleagues to say something. Those are the sources that put cases in front of a court.

## What the record shows

**Outside parties found more cases than the company did.** Among the 465 classified cases, law enforcement or a regulator leads at 166 (36%), a forensic exam after departure follows at 98 (21%), then a customer, partner or competitor at 88 (19%), an audit or log review at 53 (11%), a colleague or manager at 17 (4%), a monitoring or DLP alert at 15 (3%), public exposure at 15 (3%) and the insider's own disclosure at 13 (3%). United States v. WILLIAMS (2025, plea) is the shape of it: a current general manager moved defence trade secrets to a personal device from April 2022, and the company learned in October 2024 when an unauthorised software broker turned up holding its products ([link](https://www.courtlistener.com/docket/71644575/united-states-v-williams/)). What to do: treat an outside report as a likely first signal and build the intake for it, because the record says that is where the news arrives.

**In the proven tier, internal and external detection split evenly, and the counts are small.** The 119 adjudicated or admitted cases classify 36 ways: a customer, partner or competitor 11, a forensic exam after departure 8, law enforcement or a regulator 6, a monitoring or DLP alert 4, an audit or log review 4, the insider's disclosure 2, a colleague 1. Seventeen were found by the company and seventeen by outsiders. Compulife Software v. Rutstein (2024, adjudicated) is one of the few technical catches: a scraping attack on a quote database was noticed by request volume ([link](https://www.courtlistener.com/opinion/10027422/compulife-software-inc-v-binyomin-rutstein/)). United States v. Davis (2022, conviction) was built by a government forensic auditor tracing fund flows through thousands of pages of bank records ([link](https://www.courtlistener.com/opinion/8511555/united-states-v-davis/)). What to do: the cases that reach a verdict are the ones where someone did the reconciliation work; fund it before the alerting.

**Audits find money, forensic exams find files.** The audit or log review family (53 cases) is where embezzlement surfaces: a former clinic employee sentenced in 2026 was found by a financial audit or reconciliation ([link](https://www.justice.gov/usao-wdla/pr/former-employee-lafayette-medical-clinics-sentenced-embezzling-more-500k)), and the Bombay High Court revision in CRIR/51/2006 (2007, conviction) began when head office noticed a shortage of funds ([link](https://indian-high-court-judgments.s3.amazonaws.com/data/pdf/year%3D2007/court%3D27_1/bench%3Dhcbgoa/HCBM050026742006_1_2007-11-20.pdf)). The forensic-exam family (98 cases) is where copied data surfaces, almost always after the person has left. What to do: these are two different reviews with two different owners, finance and security, and both need a trigger that fires without a complaint.

**Regulators watch markets the company cannot.** United States v. John Afriyie (2022, conviction) shows the pattern behind the law-enforcement family: an analyst traded options on a pending acquisition, and prosecutors and the SEC began investigating shortly after he sold ([link](https://www.courtlistener.com/opinion/6445487/united-states-v-john-afriyie/)). The corpus's largest single technique cluster is insider trading (IF016.004, 256 cases), and those cases come to light through market surveillance no employer runs. What to do: for information that moves a share price, the detection control is a disclosure and trading-window policy with evidence, not an endpoint agent.

**Named tools are almost absent from the catch.** Across 1,485 cases, a tool is named as having caught the insider four times: a Symantec data-loss-prevention system, a WinMagic SecureDoc platform, Cloudflare, and an HPE ethics hotline. Tools named as misused are plentiful: email 46, WhatsApp 13, Google Drive 9, Zoom 7, Gmail 6, OneDrive 6, pen drive 6. Tools named as having traced the activity after the fact are a Jamf Protect and a Splunk mention. What to do: when a control fires, preserve its output in a form a filing can cite; the record shows that evidence is scarce, and a hotline counts as a control.

## Where this meets the outside picture

The fraud record outside this corpus says the same thing with bigger numbers. The Association of Certified Fraud Examiners' 2024 Report to the Nations, as summarised by the Center for Audit Quality and by Porte Brown, found 43 percent of occupational frauds were first detected by a tip, with internal audit second at 14 percent and management review third at 13 percent; 52 percent of tips came from employees, 21 percent from customers and 11 percent from vendors. The ACFE's own hotline guidance says an organisation with a dedicated hotline is nearly twice as likely to catch fraud by tip. In this corpus the colleague family is small (17 cases) and the customer-and-partner family is large (88); the difference is that filings record who brought the case, and an employee tip usually becomes an audit or a forensic exam before it becomes a complaint.

CERT's own case coding uses the same categories this briefing does. The SEI's description of the CERT Insider Threat Database lists detection by software, audit, non-technical means and system failure, and records who detected it, including IT staff, customers and law enforcement. The 2006 CERT and Secret Service briefing on insider threats, archived by the National Security Archive, found fraud cases detected through system irregularities and non-technical means, and theft of confidential information detected by non-technical means in most cases and by system irregularity in about half. Twenty years on, the court record reads the same way.

On time, the Ponemon Institute's 2025 Cost of Insider Risks report, as released through GlobeNewswire, put the average time to contain an insider incident at 81 days, down from 86 in 2023, with an average annual cost of 17.4 million dollars. The corpus cannot measure days to detection, but a detection family led by outside parties and post-departure exams is consistent with incidents that run for months before anyone looks.

## Limits

- Detection families are regex over the enricher's prose. 896 cases (60%) do not match any family and 124 (8%) give no detection text; the findings describe the 465 that match. Treat family counts as a lower bound on each method, not a share of all cases.
- The families overlap in life: an employee tip that triggers an audit is coded once, by whichever phrase the enricher used.
- The adjudicated slice classifies only 36 cases, so its figures are counts, not percentages.
- Posture never promotes. A method stamped "alleged" under a conviction posture stays alleged; the 119 is a floor on proven cases.
- Jurisdiction is the source court: US 956, IN 457, CA 4, 68 news rows with none. Indian postures (quashing 93, bail 59) are pre-adjudication stages.
- The corpus grew by about 490 documents since the November briefing, including a new Supreme Court lane; the 2021 count rose from 54 to 103 as a result, and 2026 is a partial year.

## Where to look on the site

- EVIDENCE for the live detection and posture ledger: https://intel.thederpweb.com/#/evidence
- TOOLING for which control categories cover the techniques in this record: https://intel.thederpweb.com/#/tooling
- The insider-trading technique dossier, the regulator-detected cluster: https://intel.thederpweb.com/#/technique/IF016.004

## Sources

1. [The CERT Insider Threat Database (SEI blog)](https://www.sei.cmu.edu/blog/the-cert-insider-threat-database)
2. [Enabling and Measuring Early Detection of Insider Threats (SEI blog)](https://www.sei.cmu.edu/blog/enabling-and-measuring-early-detection-of-insider-threats)
3. [CERT and U.S. Secret Service insider threat briefing, 2006 (National Security Archive)](https://nsarchive.gwu.edu/sites/default/files/documents/2696096/Document-4.pdf)
4. [AIA: Fighting fraud, a shared responsibility — ACFE 2024 figures (Center for Audit Quality)](https://www.thecaq.org/aia-fighting-fraud-a-shared-responsibility)
5. [ACFE publishes new fraud study — 2024 Report to the Nations summary (Porte Brown)](https://blog.portebrown.com/acfe-publishes-new-fraud-study)
6. [Whistleblower hotline reports and statistics (ACFE)](https://www.acfe.com/whistleblower-hotline-report)
7. [Ponemon 2025 Cost of Insider Risks report release (GlobeNewswire via The Manila Times)](https://www.manilatimes.net/2025/02/26/tmt-newswire/globenewswire/ponemon-cybersecurity-report-insider-risk-management-enabling-early-breach-detection-and-mitigation/2062395)
8. research-pack run, all cases: https://github.com/Scubber/insider-intel/actions/runs/47130825700
9. research-pack run, adjudicated slice: https://github.com/Scubber/insider-intel/actions/runs/47130831087
