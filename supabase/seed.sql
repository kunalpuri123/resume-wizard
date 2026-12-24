insert into wizard_data.projects (id,project_name,description,impact,tech_stack,project_type,repo_url,company_name,role_title,start_date,end_date) select id,project_name,description,impact,tech_stack,project_type,repo_url,company_name,role_title,start_date,end_date from jsonb_populate_recordset(null::wizard_data.projects, $seed$[
  {
    "id": "763af707-e9a2-5aba-8b46-4fdb0c20cc18",
    "project_name": "Catalog search API",
    "description": "Built a Python search service for the retail catalog using FastAPI and PostgreSQL full-text indexing.",
    "impact": "Reduced median search latency by 38% with a Redis cache for frequent queries.",
    "tech_stack": [
      "Python",
      "FastAPI",
      "PostgreSQL",
      "Redis"
    ],
    "project_type": "professional",
    "repo_url": null,
    "company_name": "Northstar Market",
    "role_title": "Backend Engineer",
    "start_date": "Apr 2025",
    "end_date": "Present"
  },
  {
    "id": "c293b443-e595-511e-ae5b-988c67d6b1e9",
    "project_name": "Inventory pipeline",
    "description": "Designed event-driven inventory updates in Python with idempotent workers and retry queues on AWS.",
    "impact": "Cut stock reconciliation time from 45 minutes to 12 minutes across six warehouses.",
    "tech_stack": [
      "Python",
      "AWS",
      "SQL",
      "Docker"
    ],
    "project_type": "professional",
    "repo_url": null,
    "company_name": "Cedar Logistics",
    "role_title": "Software Engineer",
    "start_date": "Sep 2023",
    "end_date": "Mar 2025"
  },
  {
    "id": "db9224ae-4d6e-5b68-b6a9-b38a4077309d",
    "project_name": "Delivery automation",
    "description": "Containerized Django services and added integration tests to continuous delivery workflows in GitHub Actions.",
    "impact": "Reduced deployment failures by 24% and documented rollback steps for the on-call team.",
    "tech_stack": [
      "Django",
      "Python",
      "Docker",
      "GitHub Actions"
    ],
    "project_type": "professional",
    "repo_url": null,
    "company_name": "Orbit Systems",
    "role_title": "Platform Engineer",
    "start_date": "Mar 2022",
    "end_date": "Aug 2023"
  },
  {
    "id": "ae4576e2-0a2a-5c91-8459-7d4a721a80ec",
    "project_name": "Analytics dashboard",
    "description": "Developed a React dashboard to visualize fulfillment volumes and delayed orders for regional operations teams.",
    "impact": "Eliminated four weekly spreadsheet reports by adding scheduled exports and custom filters.",
    "tech_stack": [
      "React",
      "TypeScript",
      "PostgreSQL"
    ],
    "project_type": "professional",
    "repo_url": null,
    "company_name": "Orbit Systems",
    "role_title": "Junior Developer",
    "start_date": "Jul 2021",
    "end_date": "Feb 2022"
  },
  {
    "id": "8828228b-3530-5050-ad44-926c13fcc8e7",
    "project_name": "Payment monitoring",
    "description": "Created SQL checks to detect duplicate payment events and a dashboard for incident triage.",
    "impact": "Flagged 32 duplicate transfers before settlement during the pilot.",
    "tech_stack": [
      "SQL",
      "JavaScript",
      "Grafana"
    ],
    "project_type": "professional",
    "repo_url": null,
    "company_name": "Oak Labs",
    "role_title": "Engineering Intern",
    "start_date": "Jan 2021",
    "end_date": "May 2021"
  },
  {
    "id": "91576601-0437-543e-9da8-83b3a77e723f",
    "project_name": "Support ticket routing",
    "description": "Implemented a text classifier to route support requests to the correct engineering queue.",
    "impact": "Improved routing accuracy by 11% on an annotated validation set.",
    "tech_stack": [
      "Python",
      "scikit-learn",
      "Pandas"
    ],
    "project_type": "professional",
    "repo_url": null,
    "company_name": "Oak Labs",
    "role_title": "Data Intern",
    "start_date": "Jun 2020",
    "end_date": "Aug 2020"
  },
  {
    "id": "aa775a03-f012-5bc9-b411-3279cd9e5023",
    "project_name": "Papertrail",
    "description": "Built a semantic search application for research notes with Python and a FastAPI indexing service.",
    "impact": "Added citation previews to retrieval results and deployed the service in Docker containers.",
    "tech_stack": [
      "Python",
      "FastAPI",
      "pgvector",
      "Docker"
    ],
    "project_type": "personal",
    "repo_url": "https://github.com/example/papertrail",
    "company_name": null,
    "role_title": null,
    "start_date": null,
    "end_date": null
  },
  {
    "id": "2af6abbf-5208-5dae-8a4a-efaab8940f5b",
    "project_name": "QueryScope",
    "description": "Developed a PostgreSQL query profiler that compares execution plans and identifies slow index scans.",
    "impact": "Added Redis caching to keep repeated plan comparisons responsive for large query histories.",
    "tech_stack": [
      "PostgreSQL",
      "Python",
      "Redis",
      "React"
    ],
    "project_type": "personal",
    "repo_url": "https://github.com/example/queryscope",
    "company_name": null,
    "role_title": null,
    "start_date": null,
    "end_date": null
  },
  {
    "id": "5e949ebf-c1c4-5b4b-b93b-b37f3a115349",
    "project_name": "Field Notes",
    "description": "Created an offline-first journal in React and TypeScript with local full-text search.",
    "impact": "Implemented background synchronization and conflict detection for edits made across devices.",
    "tech_stack": [
      "React",
      "TypeScript",
      "IndexedDB"
    ],
    "project_type": "personal",
    "repo_url": "https://github.com/example/field-notes",
    "company_name": null,
    "role_title": null,
    "start_date": null,
    "end_date": null
  },
  {
    "id": "4e6f90bd-af42-543c-bd8b-c10545fafc2a",
    "project_name": "Cloud Budget",
    "description": "Built a command-line tool to analyze AWS cost reports and track daily spending by resource.",
    "impact": "Automated weekly reports with GitHub Actions and added budget alerts for individual services.",
    "tech_stack": [
      "Python",
      "AWS",
      "GitHub Actions"
    ],
    "project_type": "personal",
    "repo_url": "https://github.com/example/cloud-budget",
    "company_name": null,
    "role_title": null,
    "start_date": null,
    "end_date": null
  }
]$seed$::jsonb) on conflict do nothing;
insert into wizard_data.resume_template (id,profile_name,personal_info,base_summary,base_skills,education,certifications,other_sections) select id,profile_name,personal_info,base_summary,base_skills,education,certifications,other_sections from jsonb_populate_recordset(null::wizard_data.resume_template, $seed$[
  {
    "id": "ac4fdd15-55af-48af-a74e-1bfced092564",
    "profile_name": "default",
    "personal_info": {
      "full_name": "Alex Morgan",
      "email": "alex@example.com",
      "phone": "+1 202 555 0148",
      "location": "Austin, TX",
      "linkedin": "https://www.linkedin.com/in/example",
      "github": "https://github.com/example",
      "portfolio": "https://example.com",
      "x": ""
    },
    "base_summary": "Software engineer building Python services, search tools and data pipelines for product teams.",
    "base_skills": {
      "Languages": [
        "Python",
        "TypeScript",
        "SQL"
      ],
      "Frameworks": [
        "FastAPI",
        "React",
        "Django"
      ],
      "Infrastructure": [
        "PostgreSQL",
        "Redis",
        "Docker",
        "AWS",
        "GitHub Actions"
      ]
    },
    "education": [
      {
        "school": "Central Institute of Technology",
        "location": "Austin, TX",
        "degree": "B.S. in Computer Science",
        "date": "May 2021"
      }
    ],
    "certifications": [
      {
        "name": "AWS Certified Developer – Associate",
        "date": "Nov 2024"
      }
    ],
    "other_sections": {
      "Achievements": [
        "Won the internal engineering award for improving the reliability of inventory updates."
      ]
    }
  }
]$seed$::jsonb) on conflict do nothing;
