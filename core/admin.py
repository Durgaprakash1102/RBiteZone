
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import (
    User,
    EmailOTP,
    ProfessionalProfile,
    Experience,
    Education,
    Skill,
    ProfileSkill,
    Certification,
    Project,
    Language,
    ProfileView,
    ContactView,
    RecruiterProfile,
    TrainerProfile,
)
from .models import (
    Company,
    CompanyMembership,
    CompanyInvitation,
    CompanyJoinRequest,
    JobPlan,
    CompanySubscription,
    JobSlotAddon,
    PaymentTransaction,
    JobPosting,
    JobApplication,
)

# =========================================================
# CUSTOM USER ADMIN
# =========================================================

@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = (
        "username",
        "email",
        "phone",
        "role",
        "email_verified",
        "is_approved",
        "is_active",
        "is_staff",
    )

    list_filter = (
        "role",
        "email_verified",
        "is_approved",
        "is_active",
        "is_staff",
    )

    search_fields = (
        "username",
        "email",
        "phone",
        "first_name",
        "last_name",
    )

    ordering = ("username",)

    fieldsets = DjangoUserAdmin.fieldsets + (
        (
            "RBiteZone Account Details",
            {
                "fields": (
                    "role",
                    "phone",
                    "email_verified",
                    "is_approved",
                ),
            },
        ),
    )

    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        (
            "RBiteZone Account Details",
            {
                "fields": (
                    "email",
                    "phone",
                    "role",
                    "email_verified",
                    "is_approved",
                ),
            },
        ),
    )


# =========================================================
# REUSABLE ADMIN HELPERS
# =========================================================

def existing_field_names(model, preferred_fields):
    """Return only actual database fields from a preferred list."""
    available = {
        field.name
        for field in model._meta.get_fields()
        if getattr(field, "concrete", False)
    }

    return tuple(
        name
        for name in preferred_fields
        if name in available
    )


def text_search_fields(model):
    """Return searchable text fields available on a model."""
    return tuple(
        field.name
        for field in model._meta.fields
        if field.get_internal_type() in (
            "CharField",
            "TextField",
            "EmailField",
            "URLField",
        )
    )


class CompatibleModelAdmin(admin.ModelAdmin):
    """Model admin that uses only fields present on its model."""

    preferred_list_display = ("id",)

    def get_list_display(self, request):
        fields = existing_field_names(
            self.model,
            self.preferred_list_display,
        )

        return fields or ("__str__",)

    def get_search_fields(self, request):
        return text_search_fields(self.model)


# =========================================================
# EMAIL OTP ADMIN
# =========================================================

@admin.register(EmailOTP)
class EmailOTPAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "user",
        "purpose",
        "created_at",
        "expires_at",
        "consumed_at",
        "attempts",
    )

    list_filter = ("purpose", "created_at")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)

    # OTP hashes and metadata should not be editable in admin.
    readonly_fields = tuple(
        field.name
        for field in EmailOTP._meta.fields
    )


# =========================================================
# PROFILE INLINES
# =========================================================

class ExperienceInline(admin.TabularInline):
    model = Experience
    extra = 0
    show_change_link = True
    fields = (
        "title",
        "company",
        "location",
        "employment_type",
        "start_date",
        "end_date",
        "is_current",
    )


class EducationInline(admin.TabularInline):
    model = Education
    extra = 0
    show_change_link = True
    fields = (
        "institution",
        "qualification",
        "field_of_study",
        "start_date",
        "end_date",
        "grade",
    )


class ProfileSkillInline(admin.TabularInline):
    model = ProfileSkill
    extra = 0
    show_change_link = True
    autocomplete_fields = ("skill",)


class CertificationInline(admin.TabularInline):
    model = Certification
    extra = 0
    show_change_link = True
    fields = (
        "name",
        "issuing_organization",
        "issue_date",
        "expiry_date",
        "does_not_expire",
    )


class ProjectInline(admin.TabularInline):
    model = Project
    extra = 0
    show_change_link = True
    fields = (
        "name",
        "associated_with",
        "project_url",
        "start_date",
        "end_date",
    )


class LanguageInline(admin.TabularInline):
    model = Language
    extra = 0
    show_change_link = True
    fields = ("name", "proficiency")


# =========================================================
# SHARED PROFESSIONAL PROFILE ADMIN
# =========================================================

@admin.register(ProfessionalProfile)
class ProfessionalProfileAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "user",
        "headline",
        "location",
        "industry",
        "open_to_work",
        "profile_visibility",
    )

    list_filter = (
        "open_to_work",
        "profile_visibility",
        "industry",
    )

    search_fields = (
        "user__username",
        "user__email",
        "user__first_name",
        "user__last_name",
        "headline",
        "about",
        "location",
        "industry",
    )

    autocomplete_fields = ("user",)

    inlines = [
        ExperienceInline,
        EducationInline,
        ProfileSkillInline,
        CertificationInline,
        ProjectInline,
        LanguageInline,
    ]


# =========================================================
# RECRUITER PROFILE ADMIN
# =========================================================

@admin.register(RecruiterProfile)
class RecruiterProfileAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "user",
        "full_name",
        "job_title",
        "company_name",
        "location",
    )

    search_fields = (
        "user__username",
        "user__email",
        "full_name",
        "job_title",
        "company_name",
        "work_email",
        "location",
    )

    autocomplete_fields = ("user",)


# =========================================================
# TRAINER PROFILE ADMIN
# =========================================================

@admin.register(TrainerProfile)
class TrainerProfileAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "user",
        "full_name",
        "headline",
        "years_experience",
        "approval_status",
    )

    list_filter = ("approval_status",)

    search_fields = (
        "user__username",
        "user__email",
        "full_name",
        "headline",
        "expertise",
        "biography",
    )

    autocomplete_fields = ("user",)


# =========================================================
# SKILL ADMIN
# =========================================================

@admin.register(Skill)
class SkillAdmin(CompatibleModelAdmin):
    preferred_list_display = ("name",)
    search_fields = ("name",)
    ordering = ("name",)


@admin.register(ProfileSkill)
class ProfileSkillAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "profile",
        "skill",
        "proficiency",
        "years_experience",
    )

    list_filter = ("proficiency",)
    autocomplete_fields = ("profile", "skill")


# =========================================================
# EXPERIENCE ADMIN
# =========================================================

@admin.register(Experience)
class ExperienceAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "profile",
        "title",
        "company",
        "employment_type",
        "start_date",
        "end_date",
        "is_current",
    )

    list_filter = ("employment_type", "is_current")
    search_fields = (
        "title",
        "company",
        "location",
        "profile__user__username",
        "profile__user__email",
    )

    autocomplete_fields = ("profile",)


# =========================================================
# EDUCATION ADMIN
# =========================================================

@admin.register(Education)
class EducationAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "profile",
        "institution",
        "qualification",
        "field_of_study",
        "start_date",
        "end_date",
    )

    search_fields = (
        "institution",
        "qualification",
        "field_of_study",
        "profile__user__username",
    )

    autocomplete_fields = ("profile",)


# =========================================================
# CERTIFICATION ADMIN
# =========================================================

@admin.register(Certification)
class CertificationAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "profile",
        "name",
        "issuing_organization",
        "issue_date",
        "expiry_date",
    )

    search_fields = (
        "name",
        "issuing_organization",
        "credential_id",
        "profile__user__username",
    )

    autocomplete_fields = ("profile",)


# =========================================================
# PROJECT ADMIN
# =========================================================

@admin.register(Project)
class ProjectAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "profile",
        "name",
        "associated_with",
        "start_date",
        "end_date",
    )

    search_fields = (
        "name",
        "description",
        "associated_with",
        "profile__user__username",
    )

    autocomplete_fields = ("profile",)


# =========================================================
# LANGUAGE ADMIN
# =========================================================

@admin.register(Language)
class LanguageAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "profile",
        "name",
        "proficiency",
    )

    list_filter = ("proficiency",)
    search_fields = (
        "name",
        "profile__user__username",
    )

    autocomplete_fields = ("profile",)


# =========================================================
# PROFILE VIEW ACTIVITY
# =========================================================
# =========================================================
# PROFILE VIEW ACTIVITY
# =========================================================

@admin.register(ProfileView)
class ProfileViewAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "profile",
        "viewer",
        "viewed_at",
    )

    list_filter = ("viewed_at",)
    date_hierarchy = "viewed_at"
    ordering = ("-viewed_at",)

    # Only include autocomplete fields that actually exist.
    autocomplete_fields = existing_field_names(
        ProfileView,
        ("profile", "viewer"),
    )


# =========================================================
# CONTACT VIEW ACTIVITY
# =========================================================

@admin.register(ContactView)
class ContactViewAdmin(CompatibleModelAdmin):
    preferred_list_display = (
        "profile",
        "viewer",
        "viewed_at",
    )

    list_filter = ("viewed_at",)
    date_hierarchy = "viewed_at"
    ordering = ("-viewed_at",)

    # Only include autocomplete fields that actually exist.
    autocomplete_fields = existing_field_names(
        ContactView,
        ("profile", "viewer"),
    )

@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("name", "industry", "created_by", "is_verified", "is_active", "created_at")
    list_filter = ("is_verified", "is_active", "industry")
    search_fields = ("name", "website", "headquarters", "created_by__email")
    readonly_fields = ("slug", "created_at", "updated_at")


@admin.register(CompanyMembership)
class CompanyMembershipAdmin(admin.ModelAdmin):
    list_display = ("company", "user", "role", "is_active", "can_manage_jobs", "can_manage_billing")
    list_filter = ("role", "is_active")
    search_fields = ("company__name", "user__username", "user__email")


@admin.register(CompanyInvitation)
class CompanyInvitationAdmin(admin.ModelAdmin):
    list_display = ("company", "email", "role", "status", "expires_at", "invited_by")
    list_filter = ("status", "role")
    search_fields = ("company__name", "email")
    readonly_fields = ("token", "created_at")


@admin.register(CompanyJoinRequest)
class CompanyJoinRequestAdmin(admin.ModelAdmin):
    list_display = ("company", "user", "status", "created_at", "reviewed_by")
    list_filter = ("status",)
    search_fields = ("company__name", "user__username", "user__email")


@admin.register(JobPlan)
class JobPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "price", "currency", "active_job_slots", "billing_period_days", "is_free", "is_active")
    list_filter = ("is_free", "is_active", "currency")
    search_fields = ("name", "code")


@admin.register(CompanySubscription)
class CompanySubscriptionAdmin(admin.ModelAdmin):
    list_display = ("company", "plan", "status", "starts_at", "ends_at")
    list_filter = ("status", "plan")
    search_fields = ("company__name", "plan__name")


@admin.register(JobSlotAddon)
class JobSlotAddonAdmin(admin.ModelAdmin):
    list_display = ("company", "slots", "starts_at", "expires_at", "is_active")
    list_filter = ("is_active",)


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ("company", "plan", "amount", "currency", "status", "provider_order_id", "created_at")
    list_filter = ("status", "provider", "currency")
    search_fields = ("company__name", "provider_order_id", "provider_payment_id")
    readonly_fields = (
        "company", "plan", "initiated_by", "amount", "currency", "provider",
        "provider_order_id", "provider_payment_id", "provider_signature",
        "status", "created_at", "paid_at",
    )


@admin.register(JobPosting)
class JobPostingAdmin(admin.ModelAdmin):
    list_display = ("title", "company", "posted_by", "employment_type", "work_mode", "status", "published_at")
    list_filter = ("status", "employment_type", "work_mode")
    search_fields = ("title", "company__name", "posted_by__username", "location")
    readonly_fields = ("created_at", "updated_at", "published_at")


@admin.register(JobApplication)
class JobApplicationAdmin(admin.ModelAdmin):
    list_display = ("job", "applicant", "status", "applied_at")
    list_filter = ("status",)
    search_fields = ("job__title", "applicant__username", "applicant__email")
    readonly_fields = ("job", "applicant", "resume", "cover_letter", "applied_at", "updated_at")


from .models import (
    ConnectionRequest,
    UserFollow,
    CompanyFollow,
    FeedPost,
    FeedLike,
    FeedComment,
    FeedNotification,
)

admin.site.register(ConnectionRequest)
admin.site.register(UserFollow)
admin.site.register(CompanyFollow)
admin.site.register(FeedPost)
admin.site.register(FeedLike)
admin.site.register(FeedComment)
admin.site.register(FeedNotification)

from .models import *

admin.site.register(Course)
admin.site.register(CourseLesson)
admin.site.register(CourseEnrollment)
admin.site.register(CourseLessonProgress)   
admin.site.register(CoursePayment)