from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import (
    Company,
    CompanyMembership,
    CompanySubscription,
    JobSlotAddon,
    JobPosting,
    JobPlan,
    ProfessionalPremiumPlan,
    ProfessionalPremiumSubscription,
    Course,
)


def active_membership(user, company):
    return CompanyMembership.objects.filter(
        user=user, company=company, is_active=True
    ).first()


def can_manage_company(user, company):
    membership = active_membership(user, company)
    return bool(membership and membership.role == CompanyMembership.Role.ADMIN)


def can_manage_members(user, company):
    membership = active_membership(user, company)
    return bool(membership and (
        membership.role == CompanyMembership.Role.ADMIN
        or membership.can_manage_members
    ))


def can_manage_billing(user, company):
    membership = active_membership(user, company)
    return bool(membership and (
        membership.role == CompanyMembership.Role.ADMIN
        or membership.can_manage_billing
    ))


def can_manage_jobs(user, company):
    membership = active_membership(user, company)
    return bool(membership and (
        membership.role == CompanyMembership.Role.ADMIN
        or membership.can_manage_jobs
    ))


def current_subscription(company):
    now = timezone.now()
    return (
        CompanySubscription.objects.filter(
            company=company,
            status=CompanySubscription.Status.ACTIVE,
            starts_at__lte=now,
            ends_at__gt=now,
        )
        .select_related("plan")
        .order_by("-ends_at")
        .first()
    )


def company_has_active_subscription(company):
    return current_subscription(company) is not None


def active_job_count(company):
    # Published jobs retain their slots during an expired subscription.
    # They become publicly visible again when the company renews.
    return JobPosting.objects.filter(
        company=company,
        status=JobPosting.Status.PUBLISHED,
    ).count()


def job_slot_allowance(company):
    subscription = current_subscription(company)
    plan_slots = subscription.plan.active_job_slots if subscription else 0
    now = timezone.now()
    addon_slots = sum(
        JobSlotAddon.objects.filter(
            company=company,
            is_active=True,
            starts_at__lte=now,
            expires_at__gt=now,
        ).values_list("slots", flat=True)
    )
    return plan_slots + addon_slots


def available_job_slots(company):
    return max(0, job_slot_allowance(company) - active_job_count(company))


def may_publish_job(company):
    return available_job_slots(company) > 0


@transaction.atomic
def create_company_for_recruiter(user, cleaned_data):
    if user.role != user.Role.RECRUITER:
        raise PermissionError("Only recruiter accounts can create company pages.")

    company = Company.objects.create(created_by=user, **cleaned_data)
    CompanyMembership.objects.create(
        company=company,
        user=user,
        role=CompanyMembership.Role.ADMIN,
        can_edit_company=True,
        can_manage_members=True,
        can_manage_jobs=True,
        can_manage_billing=True,
        is_active=True,
    )
    free_plan = JobPlan.objects.filter(
        is_free=True, is_active=True
    ).order_by("price").first()
    if free_plan:
        now = timezone.now()
        CompanySubscription.objects.create(
            company=company,
            plan=free_plan,
            status=CompanySubscription.Status.ACTIVE,
            starts_at=now,
            ends_at=now + timedelta(days=free_plan.billing_period_days),
        )
    return company


def current_professional_premium(user):
    if not user or not getattr(user, "is_authenticated", False):
        return None
    now = timezone.now()
    return (
        ProfessionalPremiumSubscription.objects.filter(
            user=user,
            status=ProfessionalPremiumSubscription.Status.ACTIVE,
            starts_at__lte=now,
            ends_at__gt=now,
        )
        .select_related("plan")
        .order_by("-ends_at")
        .first()
    )


def is_professional_premium(user):
    return current_professional_premium(user) is not None


def seed_professional_premium_plan():
    return ProfessionalPremiumPlan.objects.get_or_create(
        code="premium",
        defaults={
            "name": "RBiteZone Premium",
            "description": (
                "Full profile-view analytics, contact-view analytics, "
                "Premium profile badge and unlimited trainer course publishing."
            ),
            "price": 499,
            "currency": "INR",
            "duration_days": 30,
            "is_active": True,
        },
    )[0]


def trainer_has_unlimited_course_access(user):
    return bool(
        getattr(user, "is_admin_created_trainer", False)
        or is_professional_premium(user)
    )


def sync_trainer_course_entitlements(user):
    """
    Free trainers can keep one published course (the oldest).
    Extra courses are unpublished and marked as automatically suspended.
    Premium/admin-created trainers can restore only those auto-suspended
    courses. Manually unpublished courses are never auto-published.
    """
    if not user or getattr(user, "role", None) != user.Role.TRAINER:
        return {"restored": 0, "suspended": 0}

    with transaction.atomic():
        courses = Course.objects.select_for_update().filter(
            trainer=user
        ).order_by("created_at", "pk")

        if trainer_has_unlimited_course_access(user):
            restored = courses.filter(
                premium_suspended=True
            ).update(
                is_published=True,
                premium_suspended=False,
                updated_at=timezone.now(),
            )
            return {"restored": restored, "suspended": 0}

        # The oldest currently published course is retained. If it was
        # previously suspended and the trainer manually unpublished the
        # former first course, the oldest suspended course becomes the one
        # free publishing entitlement.
        published = list(courses.filter(
            is_published=True,
            premium_suspended=False,
        ))
        suspended = list(courses.filter(premium_suspended=True))

        if published:
            keep = published[0]
            to_suspend = published[1:]
            for course in to_suspend:
                course.is_published = False
                course.premium_suspended = True
                course.save(update_fields=[
                    "is_published", "premium_suspended", "updated_at"
                ])
            return {"restored": 0, "suspended": len(to_suspend)}

        if suspended:
            keep = suspended[0]
            keep.is_published = True
            keep.premium_suspended = False
            keep.save(update_fields=[
                "is_published", "premium_suspended", "updated_at"
            ])
            return {"restored": 1, "suspended": 0}

        return {"restored": 0, "suspended": 0}


def trainer_published_course_count(user):
    return Course.objects.filter(
        trainer=user,
        is_published=True,
        premium_suspended=False,
    ).count()


def trainer_can_publish_another_course(user):
    return (
        trainer_has_unlimited_course_access(user)
        or trainer_published_course_count(user) < 1
    )


# ============================================================
# SHARED PROFILE COMPLETION
# ============================================================

def calculate_profile_completion(user):
    """
    Shared completion score for Professional, Recruiter and Trainer.
    Does not depend on Premium status.
    """

    from .models import ProfessionalProfile

    profile = ProfessionalProfile.objects.filter(user=user).first()

    if not profile:
        return {
            "percentage": 0,
            "completed": 0,
            "total": 12,
            "items": [],
            "missing": ["Create your professional profile"],
        }

    checks = [
        ("First name", bool(user.first_name)),
        ("Last name", bool(user.last_name)),
        ("Profile photo", bool(profile.profile_photo)),
        ("Professional headline", bool(profile.headline)),
        ("About section", bool(profile.about)),
        ("Location", bool(profile.location)),
        ("Industry", bool(profile.industry)),
        ("Skills", profile.profile_skills.exists()),
        ("Experience", profile.experiences.exists()),
        ("Education", profile.education.exists()),
        ("Certifications", profile.certifications.exists()),
        (
            "Professional links",
            bool(
                profile.linkedin_url
                or profile.github_url
                or profile.portfolio_url
                or profile.website
            ),
        ),
    ]

    completed = sum(1 for _, done in checks if done)
    total = len(checks)

    return {
        "percentage": round((completed / total) * 100),
        "completed": completed,
        "total": total,
        "items": [
            {"label": label, "done": done}
            for label, done in checks
        ],
        "missing": [
            label for label, done in checks if not done
        ],
    }


def get_resume_prefill_data(user):
    """
    Imports existing shared ProfessionalProfile information.
    Recruiter and Trainer use exactly the same shared profile.
    """

    from .models import ProfessionalProfile

    profile = ProfessionalProfile.objects.filter(
        user=user
    ).first()

    if not profile:
        return {}

    experience = [
        {
            "title": item.title,
            "company": item.company,
            "location": item.location,
            "start_date": item.start_date.isoformat() if item.start_date else "",
            "end_date": item.end_date.isoformat() if item.end_date else "",
            "is_current": item.is_current,
            "description": item.description,
        }
        for item in profile.experiences.all()
    ]

    education = [
        {
            "institution": item.institution,
            "qualification": item.qualification,
            "field_of_study": item.field_of_study,
            "start_date": item.start_date.isoformat() if item.start_date else "",
            "end_date": item.end_date.isoformat() if item.end_date else "",
            "grade": item.grade,
            "description": item.description,
        }
        for item in profile.education.all()
    ]

    skills = [
        {
            "name": item.skill.name,
            "proficiency": item.proficiency,
            "years_experience": str(item.years_experience),
        }
        for item in profile.profile_skills.select_related("skill")
    ]

    certifications = [
        {
            "name": item.name,
            "organization": item.issuing_organization,
            "issue_date": item.issue_date.isoformat() if item.issue_date else "",
            "credential_url": item.credential_url,
        }
        for item in profile.certifications.all()
    ]

    projects = [
        {
            "name": item.name,
            "description": item.description,
            "url": item.project_url,
            "technologies": "",
        }
        for item in profile.projects.all()
    ]

    languages = [
        {
            "name": item.name,
            "proficiency": item.proficiency,
        }
        for item in profile.languages.all()
    ]

    return {
        "headline": profile.headline,
        "professional_summary": profile.about,
        "location": profile.location,
        "linkedin_url": profile.linkedin_url,
        "github_url": profile.github_url,
        "portfolio_url": profile.portfolio_url,
        "website": profile.website,
        "skills": skills,
        "experience": experience,
        "education": education,
        "certifications": certifications,
        "projects": projects,
        "languages": languages,
        "achievements": [
            {"description": line.strip()}
            for line in profile.achievements.splitlines()
            if line.strip()
        ],
    }
