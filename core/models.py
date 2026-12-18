
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
import uuid
from django.utils.text import slugify
from django.core.validators import MinValueValidator, MaxValueValidator

class User(AbstractUser):
    class Role(models.TextChoices):
        SUPERUSER = "SUPERUSER", "Superuser"
        PROFESSIONAL = "PROFESSIONAL", "Professional"
        RECRUITER = "RECRUITER", "Recruiter"
        TRAINER = "TRAINER", "Trainer"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.PROFESSIONAL,
        db_index=True,
    )
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=25, unique=True, null=True, blank=True)
    email_verified = models.BooleanField(default=False)
    is_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_premium = models.BooleanField(default=False, db_index=True)
    is_admin_created_trainer = models.BooleanField(default=False)
    
    def __str__(self):
        return f"{self.username} ({self.role})"


class EmailOTP(models.Model):
    class Purpose(models.TextChoices):
        REGISTRATION = "REGISTRATION", "Registration"
        LOGIN = "LOGIN", "Login"
        PASSWORD_RESET = "PASSWORD_RESET", "Password reset"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="email_otps",
    )
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    requested_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user.username} - {self.purpose}"


class ProfessionalProfile(models.Model):
    """Shared LinkedIn-style profile for professionals, recruiters and trainers."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="professional_profile",
    )
    profile_photo = models.ImageField(
        upload_to="profiles/photos/", blank=True, null=True
    )
    cover_photo = models.ImageField(
        upload_to="profiles/covers/", blank=True, null=True
    )
    headline = models.CharField(max_length=220, blank=True)
    about = models.TextField(blank=True)
    location = models.CharField(max_length=160, blank=True)
    industry = models.CharField(max_length=160, blank=True)

    website = models.URLField(blank=True)
    linkedin_url = models.URLField(blank=True)
    github_url = models.URLField(blank=True)
    portfolio_url = models.URLField(blank=True)

    open_to_work = models.BooleanField(default=False)
    PROFILE_VISIBILITY_CHOICES = [
        ("PUBLIC", "Public — anyone can view"),
        ("SIGNED_IN", "Signed-in users only"),
        ("RECRUITERS", "Recruiters only"),
        ("PRIVATE", "Private — only me"),
    ]

    profile_visibility = models.CharField(
        max_length=20,
        choices=PROFILE_VISIBILITY_CHOICES,
        default="PUBLIC",
    )

    # Shared profile preferences and additional details
    professional_interests = models.TextField(blank=True)
    achievements = models.TextField(blank=True)
    profile_views_enabled = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username}'s profile"

    @property
    def display_name(self):
        return self.user.get_full_name() or self.user.username


class Experience(models.Model):
    profile = models.ForeignKey(
        ProfessionalProfile,
        on_delete=models.CASCADE,
        related_name="experiences",
    )
    title = models.CharField(max_length=180)
    company = models.CharField(max_length=180)
    location = models.CharField(max_length=160, blank=True)
    employment_type = models.CharField(max_length=40, blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["-is_current", "-start_date"]

    def __str__(self):
        return f"{self.title} at {self.company}"


class Education(models.Model):
    profile = models.ForeignKey(
        ProfessionalProfile,
        on_delete=models.CASCADE,
        related_name="education",
    )
    institution = models.CharField(max_length=180)
    qualification = models.CharField(max_length=180)
    field_of_study = models.CharField(max_length=180, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    grade = models.CharField(max_length=80, blank=True)
    description = models.TextField(blank=True)

    def __str__(self):
        return f"{self.qualification} - {self.institution}"


class Skill(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ProfileSkill(models.Model):
    profile = models.ForeignKey(
        ProfessionalProfile,
        on_delete=models.CASCADE,
        related_name="profile_skills",
    )
    skill = models.ForeignKey(Skill, on_delete=models.CASCADE)
    proficiency = models.CharField(
        max_length=20,
        choices=[
            ("BEGINNER", "Beginner"),
            ("INTERMEDIATE", "Intermediate"),
            ("ADVANCED", "Advanced"),
            ("EXPERT", "Expert"),
        ],
        default="INTERMEDIATE",
    )
    years_experience = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(80)],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "skill"],
                name="unique_profile_skill",
            )
        ]

    def __str__(self):
        return f"{self.profile.user.username} - {self.skill.name}"


class Certification(models.Model):
    profile = models.ForeignKey(
        ProfessionalProfile,
        on_delete=models.CASCADE,
        related_name="certifications",
    )
    name = models.CharField(max_length=180)
    issuing_organization = models.CharField(max_length=180)
    issue_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    credential_id = models.CharField(max_length=160, blank=True)
    credential_url = models.URLField(blank=True)
    does_not_expire = models.BooleanField(default=False)

    def __str__(self):
        return self.name


class Project(models.Model):
    profile = models.ForeignKey(
        ProfessionalProfile,
        on_delete=models.CASCADE,
        related_name="projects",
    )
    name = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    project_url = models.URLField(blank=True)
    associated_with = models.CharField(max_length=180, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.name


class Language(models.Model):
    profile = models.ForeignKey(
        ProfessionalProfile,
        on_delete=models.CASCADE,
        related_name="languages",
    )
    name = models.CharField(max_length=100)
    proficiency = models.CharField(
        max_length=20,
        choices=[
            ("BASIC", "Basic"),
            ("CONVERSATIONAL", "Conversational"),
            ("PROFESSIONAL", "Professional"),
            ("NATIVE", "Native / bilingual"),
        ],
        default="PROFESSIONAL",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "name"],
                name="unique_profile_language",
            )
        ]

    def __str__(self):
        return self.name


class ProfileView(models.Model):
    profile = models.ForeignKey(
        ProfessionalProfile,
        on_delete=models.CASCADE,
        related_name="views",
    )
    viewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="profile_views_made",
    )
    viewed_at = models.DateTimeField(auto_now_add=True)


class ContactView(models.Model):
    profile = models.ForeignKey(
        ProfessionalProfile,
        on_delete=models.CASCADE,
        related_name="contact_views",
    )
    viewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="contact_views_made",
    )
    viewed_at = models.DateTimeField(auto_now_add=True)


class RecruiterProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recruiter_profile",
    )
    full_name = models.CharField(max_length=180, blank=True)
    job_title = models.CharField(max_length=180, blank=True)
    company_name = models.CharField(max_length=180, blank=True)
    work_email = models.EmailField(blank=True)
    location = models.CharField(max_length=160, blank=True)
    phone_visible = models.BooleanField(default=False)
    about = models.TextField(blank=True)

    # Recruiter-specific sections
    hiring_specializations = models.TextField(blank=True)
    industries_hired_for = models.TextField(blank=True)
    years_recruiting_experience = models.PositiveSmallIntegerField(default=0)
    company_website = models.URLField(blank=True)

    def __str__(self):
        return self.full_name or self.user.username


class TrainerProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="trainer_profile",
    )
    full_name = models.CharField(max_length=180, blank=True)
    headline = models.CharField(max_length=220, blank=True)
    expertise = models.TextField(blank=True)
    biography = models.TextField(blank=True)
    years_experience = models.PositiveSmallIntegerField(default=0)
    website = models.URLField(blank=True)

    # Trainer-specific sections
    teaching_approach = models.TextField(blank=True)
    specializations = models.TextField(blank=True)
    languages_taught_in = models.CharField(max_length=250, blank=True)
    professional_experience = models.TextField(blank=True)

    approval_status = models.CharField(
        max_length=12,
        choices=[
            ("PENDING", "Pending"),
            ("APPROVED", "Approved"),
            ("REJECTED", "Rejected"),
        ],
        default="PENDING",
    )

    def __str__(self):
        return self.full_name or self.user.username


class Company(models.Model):
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=230, unique=True, blank=True)
    logo = models.ImageField(upload_to="companies/logos/", blank=True, null=True)
    cover_image = models.ImageField(upload_to="companies/covers/", blank=True, null=True)
    tagline = models.CharField(max_length=250, blank=True)
    description = models.TextField(blank=True)
    industry = models.CharField(max_length=160, blank=True)
    company_size = models.CharField(max_length=50, blank=True)
    website = models.URLField(blank=True)
    headquarters = models.CharField(max_length=180, blank=True)
    founded_year = models.PositiveSmallIntegerField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_companies",
    )
    is_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:200] or "company"
            candidate = base
            counter = 2
            while Company.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                candidate = f"{base}-{counter}"
                counter += 1
            self.slug = candidate
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class CompanyMembership(models.Model):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Company Admin"
        RECRUITER = "RECRUITER", "Recruiter"
        BILLING_MANAGER = "BILLING_MANAGER", "Billing Manager"

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_memberships",
    )
    role = models.CharField(
        max_length=20, choices=Role.choices, default=Role.RECRUITER
    )
    can_edit_company = models.BooleanField(default=False)
    can_manage_members = models.BooleanField(default=False)
    can_manage_jobs = models.BooleanField(default=True)
    can_manage_billing = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "user"],
                name="unique_company_membership",
            )
        ]
        ordering = ["company__name", "user__username"]

    def __str__(self):
        return f"{self.user.username} - {self.company.name} ({self.role})"

    @property
    def is_admin(self):
        return self.role == self.Role.ADMIN

class CompanyInvitation(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        REVOKED = "REVOKED", "Revoked"
        EXPIRED = "EXPIRED", "Expired"

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="invitations"
    )
    email = models.EmailField()
    role = models.CharField(
        max_length=20,
        choices=CompanyMembership.Role.choices,
        default=CompanyMembership.Role.RECRUITER,
    )
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="company_invitations_sent",
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING
    )
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.email} -> {self.company.name}"


class CompanyJoinRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        CANCELLED = "CANCELLED", "Cancelled"

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="join_requests"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_join_requests",
    )
    message = models.TextField(blank=True)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_join_requests_reviewed",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "user"],
                condition=models.Q(status="PENDING"),
                name="unique_pending_company_join_request",
            )
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user.username} requests {self.company.name}"

class JobPlan(models.Model):
    name = models.CharField(max_length=100, unique=True)
    code = models.SlugField(max_length=50, unique=True)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="INR")
    billing_period_days = models.PositiveSmallIntegerField(default=30)
    active_job_slots = models.PositiveSmallIntegerField(default=1)
    is_free = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["price"]

    def __str__(self):
        return f"{self.name} ({self.currency} {self.price})"


class CompanySubscription(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        PENDING = "PENDING", "Pending payment"
        EXPIRED = "EXPIRED", "Expired"
        CANCELLED = "CANCELLED", "Cancelled"
        PAST_DUE = "PAST_DUE", "Past due"

    company = models.ForeignKey(
        Company, on_delete=models.PROTECT, related_name="subscriptions"
    )
    plan = models.ForeignKey(
        JobPlan, on_delete=models.PROTECT, related_name="subscriptions"
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING
    )
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    auto_renew = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.company.name}: {self.plan.name} ({self.status})"


class JobSlotAddon(models.Model):
    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="job_slot_addons"
    )
    slots = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    starts_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    is_active = models.BooleanField(default=True)
    payment_reference = models.CharField(max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.company.name}: +{self.slots} slots"


class PaymentTransaction(models.Model):
    class Status(models.TextChoices):
        CREATED = "CREATED", "Created"
        PENDING = "PENDING", "Pending"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed"
        REFUNDED = "REFUNDED", "Refunded"

    company = models.ForeignKey(
        Company, on_delete=models.PROTECT, related_name="payments"
    )
    plan = models.ForeignKey(
        JobPlan, on_delete=models.PROTECT, related_name="payments"
    )
    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="initiated_company_payments",
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    provider = models.CharField(max_length=30, default="RAZORPAY")
    provider_order_id = models.CharField(max_length=150, blank=True, db_index=True)
    provider_payment_id = models.CharField(max_length=150, blank=True, db_index=True)
    provider_signature = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.CREATED
    )
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    
    refund_id = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )
    refund_status = models.CharField(
        max_length=30,
        blank=True,
        default="",
    )
    refund_error = models.TextField(
        blank=True,
        default="",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.company.name} - {self.amount} {self.currency} - {self.status}"


class JobPosting(models.Model):
    class EmploymentType(models.TextChoices):
        FULL_TIME = "FULL_TIME", "Full-time"
        PART_TIME = "PART_TIME", "Part-time"
        CONTRACT = "CONTRACT", "Contract"
        INTERNSHIP = "INTERNSHIP", "Internship"

    class WorkMode(models.TextChoices):
        ONSITE = "ONSITE", "On-site"
        HYBRID = "HYBRID", "Hybrid"
        REMOTE = "REMOTE", "Remote"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"
        CLOSED = "CLOSED", "Closed"

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="jobs"
    )
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="posted_jobs",
    )
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=230)
    description = models.TextField()
    responsibilities = models.TextField(blank=True)
    requirements = models.TextField(blank=True)
    qualifications = models.TextField(blank=True)
    employment_type = models.CharField(
        max_length=20,
        choices=EmploymentType.choices,
        default=EmploymentType.FULL_TIME,
    )
    work_mode = models.CharField(
        max_length=20,
        choices=WorkMode.choices,
        default=WorkMode.ONSITE,
    )
    location = models.CharField(max_length=180, blank=True)
    salary_min = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    salary_max = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    salary_currency = models.CharField(max_length=3, default="INR")
    vacancies = models.PositiveIntegerField(default=1)
    experience_min_years = models.PositiveSmallIntegerField(null=True, blank=True)
    experience_max_years = models.PositiveSmallIntegerField(null=True, blank=True)
    skills_required = models.TextField(blank=True)
    application_deadline = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "slug"],
                name="unique_company_job_slug",
            )
        ]

    def __str__(self):
        return f"{self.title} - {self.company.name}"


class JobApplication(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        IN_REVIEW = "IN_REVIEW", "In review"
        SHORTLISTED = "SHORTLISTED", "Shortlisted"
        INTERVIEW = "INTERVIEW", "Interview"
        OFFERED = "OFFERED", "Offer"
        REJECTED = "REJECTED", "Rejected"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    job = models.ForeignKey(
        JobPosting, on_delete=models.PROTECT, related_name="applications"
    )
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="job_applications",
    )
    resume = models.FileField(upload_to="applications/resumes/")
    cover_letter = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SUBMITTED,
    )
    recruiter_notes = models.TextField(blank=True)
    applied_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-applied_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["job", "applicant"],
                name="unique_job_application_per_user",
            )
        ]

    def __str__(self):
        return f"{self.applicant.username} -> {self.job.title}"


# ==========================================================
# RBITEZONE NETWORK, FEED AND NOTIFICATIONS
# Add at the end of core/models.py
# ==========================================================

class ConnectionRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="connection_requests_sent",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="connection_requests_received",
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    message = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["sender", "recipient"],
                name="rbz_unique_connection_direction",
            )
        ]

    def __str__(self):
        return f"{self.sender} -> {self.recipient}: {self.status}"


class UserFollow(models.Model):
    follower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="following_users",
    )
    following = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="followers_users",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["follower", "following"],
                name="rbz_unique_user_follow",
            )
        ]


class CompanyFollow(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="following_companies",
    )
    company = models.ForeignKey(
        "core.Company",
        on_delete=models.CASCADE,
        related_name="followers",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "company"],
                name="rbz_unique_company_follow",
            )
        ]


class FeedPost(models.Model):
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feed_posts",
    )
    company = models.ForeignKey(
        "core.Company",
        on_delete=models.CASCADE,
        related_name="feed_posts",
        null=True,
        blank=True,
    )
    content = models.TextField(max_length=5000, blank=True)
    image = models.ImageField(
        upload_to="feed/posts/",
        blank=True,
        null=True,
    )
    shared_post = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shares",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Post #{self.pk} by {self.author}"


class FeedLike(models.Model):
    post = models.ForeignKey(
        FeedPost,
        on_delete=models.CASCADE,
        related_name="likes",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feed_likes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["post", "user"],
                name="rbz_unique_feed_like",
            )
        ]


class FeedComment(models.Model):
    post = models.ForeignKey(
        FeedPost,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feed_comments",
    )
    content = models.CharField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Comment by {self.user} on post {self.post_id}"


class FeedNotification(models.Model):
    class NotificationType(models.TextChoices):
        CONNECTION_REQUEST = "CONNECTION_REQUEST", "Connection request"
        CONNECTION_ACCEPTED = "CONNECTION_ACCEPTED", "Connection accepted"
        POST_LIKE = "POST_LIKE", "Post liked"
        POST_COMMENT = "POST_COMMENT", "Post commented on"
        POST_SHARE = "POST_SHARE", "Post shared"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feed_notifications",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feed_notifications_sent",
    )
    notification_type = models.CharField(
        max_length=30,
        choices=NotificationType.choices,
    )
    post = models.ForeignKey(
        FeedPost,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
    )
    connection_request = models.ForeignKey(
        ConnectionRequest,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
    )
    message = models.CharField(max_length=250)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.recipient}: {self.message}"


class ChatMessage(models.Model):
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="messages_sent",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="messages_received",
    )
    content = models.TextField(max_length=4000)
    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
    )
    read_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return (
            f"Message {self.pk}: "
            f"{self.sender_id} -> {self.recipient_id}"
        )

# core/models.py

from django.conf import settings
from django.db import models
from django.utils import timezone


class ProfessionalPremiumPlan(models.Model):
    name = models.CharField(max_length=100, default="Premium")
    code = models.SlugField(max_length=50, unique=True, default="premium")
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=499)
    currency = models.CharField(max_length=3, default="INR")
    duration_days = models.PositiveIntegerField(default=30)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["price", "name"]

    def __str__(self):
        return f"{self.name} - {self.currency} {self.price}"


class ProfessionalPremiumSubscription(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACTIVE = "ACTIVE", "Active"
        EXPIRED = "EXPIRED", "Expired"
        CANCELLED = "CANCELLED", "Cancelled"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="professional_premium_subscriptions",
    )
    plan = models.ForeignKey(
        ProfessionalPremiumPlan,
        on_delete=models.PROTECT,
        related_name="subscriptions",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_current(self):
        now = timezone.now()
        return (
            self.status == self.Status.ACTIVE
            and self.starts_at is not None
            and self.ends_at is not None
            and self.starts_at <= now < self.ends_at
        )

    def __str__(self):
        return f"{self.user} - {self.plan.name} ({self.status})"


class ProfessionalPremiumPayment(models.Model):
    class Status(models.TextChoices):
        CREATED = "CREATED", "Created"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed"
        REFUND_PENDING = "REFUND_PENDING", "Refund pending"
        REFUNDED = "REFUNDED", "Refunded"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="professional_premium_payments",
    )
    plan = models.ForeignKey(
        ProfessionalPremiumPlan,
        on_delete=models.PROTECT,
    )
    subscription = models.ForeignKey(
        ProfessionalPremiumSubscription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    provider_order_id = models.CharField(max_length=100, unique=True)
    provider_payment_id = models.CharField(
        max_length=100, blank=True, default=""
    )
    provider_signature = models.CharField(
        max_length=255, blank=True, default=""
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CREATED,
    )
    refund_id = models.CharField(max_length=100, blank=True, default="")
    refund_status = models.CharField(max_length=30, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Premium payment {self.provider_order_id}"


# ============================================================
# RBITEZONE COURSES AND LEARNING
# ============================================================

import uuid
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


# ============================================================
# COURSE
# ============================================================

class Course(models.Model):
    class Level(models.TextChoices):
        BEGINNER = "BEGINNER", "Beginner"
        INTERMEDIATE = "INTERMEDIATE", "Intermediate"
        ADVANCED = "ADVANCED", "Advanced"

    trainer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_courses",
    )

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    subtitle = models.CharField(max_length=300, blank=True)
    description = models.TextField()
    category = models.CharField(max_length=100, db_index=True)

    level = models.CharField(
        max_length=20,
        choices=Level.choices,
        default=Level.BEGINNER,
    )

    thumbnail = models.ImageField(
        upload_to="course_thumbnails/",
        blank=True,
        null=True,
    )

    # Original course price
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[
            MinValueValidator(Decimal("0.00")),
        ],
    )

    is_free = models.BooleanField(default=True)

    # Discount configuration
    discount_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("100.00")),
        ],
        help_text="Percentage discount applied to the original price.",
    )

    discount_start = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Optional start date and time for the discount.",
    )

    discount_end = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Optional end date and time for the discount.",
    )

    # Optional course-specific certificate issuer override.
    # Leave blank to use the platform's certificate settings.
    certificate_organization_override = models.CharField(
        max_length=200,
        blank=True,
    )

    is_published = models.BooleanField(
        default=True,
        db_index=True,
    )

    premium_suspended = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Automatically suspended when the trainer's shared Premium entitlement expires.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["is_published", "category"],
            ),
            models.Index(
                fields=["is_published", "level"],
            ),
        ]

    def save(self, *args, **kwargs):
        self.price = self.price or Decimal("0.00")

        if self.is_free:
            self.price = Decimal("0.00")
        else:
            self.is_free = self.price <= Decimal("0.00")

        if not self.slug:
            base_slug = slugify(self.title) or "course"
            candidate = base_slug
            counter = 2

            while (
                Course.objects.filter(slug=candidate)
                .exclude(pk=self.pk)
                .exists()
            ):
                candidate = f"{base_slug}-{counter}"
                counter += 1

            self.slug = candidate

        super().save(*args, **kwargs)

    # --------------------------------------------------------
    # PRICING AND DISCOUNTS
    # --------------------------------------------------------

    @property
    def original_price(self):
        return Decimal(str(self.price or "0.00")).quantize(
            Decimal("0.01")
        )

    @property
    def is_discount_active(self):
        if self.is_free or self.original_price <= Decimal("0.00"):
            return False

        if self.discount_percentage <= Decimal("0.00"):
            return False

        now = timezone.now()

        if self.discount_start and now < self.discount_start:
            return False

        if self.discount_end and now >= self.discount_end:
            return False

        return True

    @property
    def effective_price(self):
        """
        Final course price after applying any currently active discount.
        """
        if self.is_free or self.original_price <= Decimal("0.00"):
            return Decimal("0.00")

        if not self.is_discount_active:
            return self.original_price

        discount_amount = (
            self.original_price
            * self.discount_percentage
            / Decimal("100")
        )

        final_price = self.original_price - discount_amount

        return max(
            Decimal("0.00"),
            final_price.quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP,
            ),
        )

    @property
    def discounted_price(self):
        """Alias for use in course templates."""
        return self.effective_price

    @property
    def discount_amount(self):
        if not self.is_discount_active:
            return Decimal("0.00")

        return (
            self.original_price - self.effective_price
        ).quantize(Decimal("0.01"))

    @property
    def savings_amount(self):
        return self.discount_amount

    @property
    def has_discount(self):
        return self.effective_price < self.original_price

    @property
    def discount_label(self):
        if not self.has_discount:
            return ""

        return (
            f"{self.discount_percentage.normalize()}% OFF"
        )

    # --------------------------------------------------------
    # COURSE STATISTICS
    # --------------------------------------------------------

    @property
    def lesson_count(self):
        return self.lessons.count()

    @property
    def learner_count(self):
        return self.enrollments.filter(
            status__in=[
                CourseEnrollment.Status.ACTIVE,
                CourseEnrollment.Status.COMPLETED,
            ]
        ).count()

    def __str__(self):
        return self.title


# ============================================================
# COURSE LESSON
# ============================================================

class CourseLesson(models.Model):
    class ContentType(models.TextChoices):
        VIDEO = "VIDEO", "Video"
        PDF = "PDF", "PDF document"
        TEXT = "TEXT", "Text lesson"

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="lessons",
    )

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    content_type = models.CharField(
        max_length=10,
        choices=ContentType.choices,
        default=ContentType.VIDEO,
    )

    # Store these in private storage in production.
    video_file = models.FileField(
        upload_to="private_courses/videos/",
        blank=True,
        null=True,
    )

    pdf_file = models.FileField(
        upload_to="private_courses/pdfs/",
        blank=True,
        null=True,
    )

    text_content = models.TextField(blank=True)

    allow_pdf_download = models.BooleanField(default=False)
    is_preview = models.BooleanField(default=False)

    order = models.PositiveIntegerField(default=1)
    duration_minutes = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["course", "order"],
                name="unique_course_lesson_order",
            )
        ]

    def __str__(self):
        return f"{self.course.title} — {self.title}"


# ============================================================
# COURSE ENROLLMENT
# ============================================================

class CourseEnrollment(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        COMPLETED = "COMPLETED", "Completed"
        REFUNDED = "REFUNDED", "Refunded"
        CANCELLED = "CANCELLED", "Cancelled"

    learner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="course_enrollments",
    )

    course = models.ForeignKey(
        Course,
        on_delete=models.PROTECT,
        related_name="enrollments",
    )

    status = models.CharField(
        max_length=15,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    enrolled_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-enrolled_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["learner", "course"],
                name="unique_learner_course_enrollment",
            )
        ]

    def __str__(self):
        return f"{self.learner} — {self.course}"


# ============================================================
# LESSON PROGRESS
# ============================================================

class CourseLessonProgress(models.Model):
    enrollment = models.ForeignKey(
        CourseEnrollment,
        on_delete=models.CASCADE,
        related_name="lesson_progress",
    )

    lesson = models.ForeignKey(
        CourseLesson,
        on_delete=models.CASCADE,
        related_name="learner_progress",
    )

    is_completed = models.BooleanField(default=False)

    last_position_seconds = models.PositiveIntegerField(default=0)

    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["enrollment", "lesson"],
                name="unique_enrollment_lesson_progress",
            )
        ]

    def __str__(self):
        return f"{self.enrollment} — {self.lesson.title}"


# ============================================================
# COURSE PAYMENT
# ============================================================

class CoursePayment(models.Model):
    class Status(models.TextChoices):
        CREATED = "CREATED", "Created"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed"
        REFUNDED = "REFUNDED", "Refunded"

    learner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="course_payments",
    )

    course = models.ForeignKey(
        Course,
        on_delete=models.PROTECT,
        related_name="payments",
    )

    # Store the actual amount charged, not the current course price.
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.01")),
        ],
    )

    currency = models.CharField(max_length=3, default="INR")

    provider = models.CharField(max_length=20, default="RAZORPAY")

    provider_order_id = models.CharField(
        max_length=100,
        unique=True,
    )

    provider_payment_id = models.CharField(
        max_length=100,
        blank=True,
        db_index=True,
    )

    provider_signature = models.CharField(max_length=255, blank=True)

    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.CREATED,
        db_index=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["learner", "course", "status"],
            ),
        ]

    def __str__(self):
        return f"{self.course.title} — {self.amount} {self.currency}"


# ============================================================
# PLATFORM CERTIFICATE SETTINGS
# ============================================================

class CertificateSettings(models.Model):
    """
    Platform-wide certificate branding.

    Manage these settings through a Superuser-only dashboard.
    Keep one active configuration for the platform.
    """

    organization_name = models.CharField(
        max_length=200,
        default="RBiteZone",
    )

    organization_website = models.URLField(blank=True)

    organization_logo = models.ImageField(
        upload_to="certificates/branding/",
        blank=True,
        null=True,
    )

    certificate_title = models.CharField(
        max_length=200,
        default="Certificate of Completion",
    )

    certificate_description = models.TextField(
        blank=True,
        default=(
            "This certificate is awarded in recognition of "
            "successful course completion."
        ),
    )

    signatory_name = models.CharField(
        max_length=150,
        blank=True,
    )

    signatory_designation = models.CharField(
        max_length=150,
        blank=True,
    )

    signature_image = models.ImageField(
        upload_to="certificates/signatures/",
        blank=True,
        null=True,
    )

    accent_color = models.CharField(
        max_length=7,
        default="#176B55",
        help_text="Hex color, for example #176B55.",
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Certificate settings"
        verbose_name_plural = "Certificate settings"

    def __str__(self):
        return f"Certificate settings — {self.organization_name}"


# ============================================================
# COURSE COMPLETION CERTIFICATE
# ============================================================

class CourseCertificate(models.Model):
    """
    A certificate issued to a Professional after course completion.

    Organization, learner, and course title are snapshots, so
    later configuration changes don't rewrite issued certificates.
    """

    certificate_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )

    professional = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="course_certificates",
    )

    course = models.ForeignKey(
        Course,
        on_delete=models.PROTECT,
        related_name="certificates",
    )

    organization_name = models.CharField(max_length=200)
    course_title = models.CharField(max_length=255)
    learner_name = models.CharField(max_length=200)

    issued_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-issued_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["professional", "course"],
                name="unique_certificate_per_professional_course",
            )
        ]

    def __str__(self):
        return (
            f"{self.course_title} — {self.learner_name}"
        )

    @property
    def verification_code(self):
        return str(self.certificate_id)

# ==========================================================
# PROFESSIONAL SAVED JOBS
# ==========================================================

class SavedJob(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_jobs",
    )

    # Internal RBiteZone job
    job = models.ForeignKey(
        JobPosting,
        on_delete=models.CASCADE,
        related_name="saved_by",
        null=True,
        blank=True,
    )

    # External job snapshot
    external_job_id = models.CharField(
        max_length=120,
        blank=True,
        default="",
    )
    external_source = models.CharField(
        max_length=120,
        blank=True,
        default="",
    )
    external_title = models.CharField(max_length=255, blank=True)
    external_company = models.CharField(max_length=255, blank=True)
    external_location = models.CharField(max_length=255, blank=True)
    external_apply_url = models.URLField(max_length=1000, blank=True)
    external_description = models.TextField(blank=True)

    saved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-saved_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "job"],
                name="unique_saved_job",
            ),
            models.UniqueConstraint(
                fields=["user", "external_source", "external_job_id"],
                condition=~models.Q(external_job_id=""),
                name="unique_saved_external_job",
            ),
        ]

    @property
    def is_external(self):
        return self.job_id is None

    @property
    def title(self):
        return self.external_title if self.is_external else self.job.title

    @property
    def company_name(self):
        return (
            self.external_company
            if self.is_external
            else self.job.company.name
        )

    def __str__(self):
        return f"{self.user.username} saved {self.title}"
# ==========================================================
# PROFESSIONAL JOB ALERTS
# ==========================================================

class JobAlert(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="job_alerts",
    )
    name = models.CharField(
        max_length=120,
        default="My job alert",
    )
    keywords = models.CharField(max_length=250, blank=True)
    location = models.CharField(max_length=180, blank=True)
    source = models.CharField(
        max_length=120,
        blank=True,
        help_text="RBiteZone, an external job board, or blank for all boards.",
    )
    is_active = models.BooleanField(default=True)
    last_notified_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} - {self.user.username}"


# ============================================================
# RBITEZONE PREMIUM RESUME BUILDER
# ============================================================

class Resume(models.Model):
    TEMPLATE_CHOICES = [
        ("classic", "Classic Professional"),
        ("modern", "Modern"),
        ("minimal", "Minimal"),
        ("technical", "Developer / Technical"),
        ("executive", "Executive"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="resumes",
    )

    title = models.CharField(max_length=150)
    template = models.CharField(
        max_length=30,
        choices=TEMPLATE_CHOICES,
        default="classic",
    )

    full_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    location = models.CharField(max_length=200, blank=True)

    headline = models.CharField(max_length=220, blank=True)
    professional_summary = models.TextField(blank=True)

    linkedin_url = models.URLField(blank=True)
    github_url = models.URLField(blank=True)
    portfolio_url = models.URLField(blank=True)
    website = models.URLField(blank=True)

    # Structured sections:
    # experience, education, projects, certifications,
    # achievements, languages and custom sections.
    content = models.JSONField(default=dict, blank=True)

    accent_color = models.CharField(max_length=7, default="#5146c8")
    is_default = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "-updated_at"]
        indexes = [
            models.Index(fields=["user", "is_default"]),
        ]

    def __str__(self):
        return f"{self.title} - {self.user.username}"


class PlatformAuditLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="platform_audit_actions",
    )

    action = models.CharField(max_length=100, db_index=True)
    target_type = models.CharField(max_length=100, blank=True)
    target_id = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} by {self.actor} at {self.created_at}"


from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F
from django.utils import timezone


class Advertisement(models.Model):

    class Placement(models.TextChoices):
        LEFT = "LEFT", "Left sidebar"
        RIGHT = "RIGHT", "Right sidebar"

    class Audience(models.TextChoices):
        ALL = "", "All users"
        PROFESSIONAL = "PROFESSIONAL", "Professionals"
        RECRUITER = "RECRUITER", "Recruiters"
        TRAINER = "TRAINER", "Trainers"

    title = models.CharField(max_length=150)
    description = models.CharField(max_length=300, blank=True)

    image = models.ImageField(
        upload_to="advertisements/%Y/%m/",
        help_text="Upload a banner or promotional image."
    )

    destination_url = models.URLField(max_length=1000)

    placement = models.CharField(
        max_length=10,
        choices=Placement.choices,
        default=Placement.LEFT,
        db_index=True,
    )

    target_audience = models.CharField(
        max_length=20,
        choices=Audience.choices,
        blank=True,
        default="",
        db_index=True,
    )

    is_active = models.BooleanField(default=False, db_index=True)

    starts_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    ends_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    impressions = models.PositiveBigIntegerField(default=0)
    clicks = models.PositiveBigIntegerField(default=0)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_advertisements",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["placement", "is_active", "starts_at", "ends_at"]
            ),
        ]

    def __str__(self):
        return self.title

    @property
    def is_currently_active(self):
        now = timezone.now()

        return (
            self.is_active
            and (self.starts_at is None or self.starts_at <= now)
            and (self.ends_at is None or self.ends_at > now)
        )

    @property
    def click_through_rate(self):
        if not self.impressions:
            return 0

        return round((self.clicks / self.impressions) * 100, 2)

    def clean(self):
        super().clean()

        if self.starts_at and self.ends_at:
            if self.ends_at <= self.starts_at:
                raise ValidationError({
                    "ends_at": "End date must be after the start date."
                })

        if self.destination_url:
            from urllib.parse import urlparse

            parsed = urlparse(self.destination_url)

            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValidationError({
                    "destination_url": "Enter a valid HTTP or HTTPS destination URL."
                })
