# AI-Powered Personal Job Search and Application Automation System

## System Overview
A personal AI-powered job search and application management system designed to streamline the entire job-hunting process through intelligent discovery, automated analysis, application preparation, and progress tracking. The system will identify relevant job opportunities across supported platforms, evaluate each position against the user's professional profile, prioritize the strongest matches, and assist with preparing high-quality, personalized applications.

## Run it

```
python -m pip install -r requirements.txt
python -m jobsearch ui
```

Your browser opens at http://127.0.0.1:8765 with the dashboard. Keep the terminal window open while you use it; press Ctrl+C there to stop. Use `--port 8766` if the port is busy, or `--no-browser` to open the link yourself.

From the web app you can run discovery, score jobs with Claude (export → paste into a Claude chat → import the reply), review each job's details and links, prepare and approve an application, open the company's application page, and record what you submitted. The app runs only on your computer and never submits or sends anything on your behalf.

Pages: **Overview**, **Discover** (all filters combine; a filter sheet on phones), **Saved** (bookmarks, separate from the application workflow), **Visited** (postings you opened), **AI Matches** (Claude scores, shown apart from eligibility, plus the scoring flow), **Applications**, **Companies**, **Reports**, **Sources** and **Settings** (read-only rules, schedule and refresh history). Light and dark themes follow Windows; switch with the icon at the top right.

**Changing the UI** (needs Node.js): `cd frontend && npm install && npm run dev` for live reload at http://localhost:5173 (keep `python -m jobsearch ui` running for the API), then `npm run build` to update the built app in `jobsearch/web/static/`. Frontend tests: `npm test`. Design tokens (colors for both themes, radii, shadows) live in `frontend/src/index.css`; shared components in `frontend/src/components/ui/`.

Every feature is also available from the terminal: `python -m jobsearch --help`.

### Automatic refresh every 2 hours (Windows)

```
python -m jobsearch schedule install    # once: creates the "JobSearch Refresh" task
python -m jobsearch schedule status     # last/next run and last result
python -m jobsearch schedule remove     # stop automatic refreshes
```

The task runs `python -m jobsearch refresh --trigger scheduled` at 00:00, 02:00, … 22:00 in
`refresh.timezone` (`config/settings.yaml`, default Asia/Karachi). It runs while you are logged in,
**even if the web app is closed**, but not while the PC is off or asleep; a run missed during sleep
starts as soon as the PC wakes. Only one refresh can run at a time (scheduled, manual or CLI), and a
refresh that crashed is detected and cleared automatically after 30 minutes. If Anaconda/Python moves,
run `schedule install` again. Logs: `data/logs/`.

Refresh by hand at any time: the **Refresh jobs** button in the web app, or `python -m jobsearch refresh`.

### Posting date, filters and sources

- Jobs page shows postings from the **last 24 hours** by default; switch to 7, 14, 21 or 30 days.
  Nothing older than 30 days is stored or shown. Jobs whose source gives only a date count from
  00:00 that day (tagged "date only"); jobs with no posting date go to **Needs check**.
- Only frontend, backend, full-stack and product engineering roles requiring 0–2 years, onsite or
  hybrid in Lahore, or remote and open to Pakistan (`jobsearch/eligibility.py`).
- **LinkedIn / Indeed** can't be read automatically. Use **Add job from link** on the Jobs page (or
  `python -m jobsearch add --url … --title … --company …`); the link is saved, never fetched.
  Ask Claude to search Indeed with your connector and import the results with
  `python -m jobsearch import --file indeed.json --source indeed`.
- Company boards (Greenhouse, Lever, Workable, Ashby, Recruitee) are listed in `config/sources.yaml`.
- Filters on the Jobs page combine: posting date, location, role (frontend / backend / full-stack /
  product), experience (0–1, 1–2, 0–2 years; entry-level jobs that state no years appear in all
  three), source, visited, status, fit band and search. Jobs asking for more than 2 years and
  ineligible jobs are never listed, whatever the filters.
- **View job** opens the original posting in a new tab and marks the job **Visited** (saved in the
  local database with first/last visit time and count; it survives restarts and refreshes).
  Visited only means you opened the posting: it never changes the job's status or application.
  "Just found" marks jobs first found in the last 24 hours.

## Core Capabilities

**1. Intelligent Job Discovery**  
Discover relevant job opportunities from multiple supported sources, including company career pages, job boards, and public ATS integrations. Filter opportunities by job title, required skills, experience level, location, employment type, remote eligibility, and other user-defined preferences.

**2. AI-Powered Job Analysis and Matching**  
Analyze job descriptions against the user's CV, technical skills, professional experience, education, and career preferences. Evaluate eligibility, identify skill gaps, calculate relevance scores, detect unsuitable opportunities, and rank jobs by overall suitability.

**3. Company and Opportunity Research**  
Gather relevant information about companies, their products, technologies, work environments, and job requirements. Provide concise insights to help the user understand each opportunity and make informed application decisions.

**4. Personalized Application Preparation**  
Generate tailored CV versions, professional cover letters, application responses, and recruiter outreach messages based on each job description. Maintain accuracy and consistency with the user's actual experience, qualifications, and achievements. Never fabricate professional information.

**5. Application Tracking and Management**  
Maintain a centralized record of discovered jobs, shortlisted opportunities, prepared applications, submitted applications, application statuses, deadlines, and follow-up reminders. Prevent duplicate entries and provide clear visibility into the entire application pipeline.

**6. Human-Controlled Automation**  
Automate repetitive research, analysis, organization, and preparation tasks while keeping the user in control. Every final application submission, email, and LinkedIn message must require explicit user approval. Never submit applications or send external communications independently.

## Engineering and Technical Expectations

Build the system using a practical, modular architecture with clear separation between job discovery, AI analysis, application preparation, integrations, and tracking. Implement secure authentication and session handling where required, environment-based secret management, input validation, safe file processing, appropriate permissions, error handling, structured logging, and protection against prompt injection.

Establish efficient API communication, sensible caching, duplicate prevention, rate limiting, and lightweight performance optimizations. Implement reliable routing, predictable application states, retry handling, and recovery from interrupted workflows. Consider network failures, unavailable job listings, expired positions, incomplete job descriptions, API limits, ambiguous eligibility requirements, duplicate opportunities, and invalid application data.

## Scope and Success Criteria

The objective is a fully functional, dependable personal-use MVP rather than an enterprise-scale platform. Prioritize essential features, minimal dependencies, zero additional infrastructure or API costs where possible, and compatibility with a Windows development environment.

Divide implementation into four clearly defined phases: Foundation and Job Discovery; AI Analysis and Matching; Application Preparation and Approval; Application Tracking and Follow-ups.

Each phase must include a clear implementation plan, acceptance criteria, relevant test cases, and regression checks. Validate the complete workflow through practical end-to-end testing before considering the system complete.

**Final Goal:** Deliver a secure, efficient, intelligent, and genuinely usable personal job search assistant that reduces manual effort, improves application quality, and helps the user consistently identify and pursue the most relevant career opportunities.
