EXCLUDED_JOB_TITLE_KEYWORDS = [
    "Wordpress",
    "Internship",
    "Intern",
    "Shopify",
    "Guidewire",
    "Salesforce Developer",
    "Mainframe Developer",
    "ServiceNow Developer",
    "ORMB Developer",
    "Unity Developer",
    "Expert Windows Driver Engineer",
    "Embedded Software Engineer",
]

EXCLUDED_COMPANY_KEYWORDS = [
    "Tata Consultancy Services",
    "People Prime Worldwide",
    "Lala Company",
]


def is_excluded_job(job_title: str, company_name: str) -> bool:
    comp_low = (company_name or "").lower()
    title_low = (job_title or "").lower()

    for company in EXCLUDED_COMPANY_KEYWORDS:
        if company.lower() in comp_low:
            print(f"⏭️ LinkedIn AutoAI: Skipping excluded company: {company_name}")
            return True

    for keyword in EXCLUDED_JOB_TITLE_KEYWORDS:
        if keyword.lower() in title_low:
            print(f"⏭️ LinkedIn AutoAI: Skipping excluded title keyword '{keyword}': {job_title}")
            return True

    return False
