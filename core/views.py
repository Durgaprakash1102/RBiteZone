
import hashlib
import secrets
from datetime import timedelta
import json
from django.db.models import Exists, OuterRef

from .models import *
from .services import is_professional_premium
from django.utils import timezone
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from .forms import *
from .forms import (
    RegistrationForm,
    LoginForm,
    OTPForm,
    ProfessionalProfileForm,
    ExperienceForm,
    EducationForm,
    CertificationForm,
    ProjectForm,
    ProfileSkillForm,
    RecruiterProfileForm,
    TrainerProfileForm,
)
from .models import (
    User,
    EmailOTP,
    ProfessionalProfile,
    Experience,
    Education,
    Certification,
    Project,
    Skill,
    ProfileSkill,
    Language,
    ProfileView,
    ContactView,
    RecruiterProfile,
    TrainerProfile,
)


from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.password_validation import validate_password

from .forms import (
    ChangePasswordForm,
    ForgotPasswordForm,
    ResetPasswordForm,
)
import uuid
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST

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

from .forms import (
    CompanyForm,
    CompanyJoinRequestForm,
    CompanyInviteForm,
    JobPostingForm,
    JobApplicationForm,
)
from .services import (
    active_membership,
    can_manage_company,
    can_manage_members,
    can_manage_billing,
    can_manage_jobs,
    available_job_slots,
    job_slot_allowance,
    active_job_count,
    current_subscription,
    company_has_active_subscription,
    is_professional_premium,
    sync_trainer_course_entitlements,
    trainer_can_publish_another_course,
)
from django.http import FileResponse
from django.db.models import Q, Exists, OuterRef
from django.http import JsonResponse
from django.views.decorators.http import require_GET

REG = EmailOTP.Purpose.REGISTRATION
LOGIN_OTP = EmailOTP.Purpose.LOGIN


# =========================================================
# OTP HELPERS
# =========================================================

def _hash(code):
    return hashlib.sha256(
        (settings.SECRET_KEY + code).encode()
    ).hexdigest()


def _send_otp(user, purpose, request):
    now = timezone.now()

    recent_otp = EmailOTP.objects.filter(
        user=user,
        purpose=purpose,
        created_at__gte=now - timedelta(seconds=60),
    ).exists()

    if recent_otp:
        return False

    code = f"{secrets.randbelow(1_000_000):06d}"

    EmailOTP.objects.filter(
        user=user,
        purpose=purpose,
        consumed_at__isnull=True,
    ).update(consumed_at=now)

    EmailOTP.objects.create(
        user=user,
        purpose=purpose,
        code_hash=_hash(code),
        expires_at=now + timedelta(minutes=10),
        requested_ip=request.META.get("REMOTE_ADDR"),
    )

    send_mail(
        "Your RBiteZone verification code",
        f"Your verification code is {code}. It expires in 10 minutes.",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )

    return True


def _verify_otp(user, purpose, code):
    otp = EmailOTP.objects.filter(
        user=user,
        purpose=purpose,
        consumed_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).order_by("-created_at").first()

    if not otp or otp.attempts >= 5:
        return False

    otp.attempts += 1
    otp.save(update_fields=["attempts"])

    if secrets.compare_digest(otp.code_hash, _hash(code)):
        otp.consumed_at = timezone.now()
        otp.save(update_fields=["consumed_at"])
        return True

    return False


# =========================================================
# SHARED PROFILE HELPERS
# =========================================================

def _get_shared_profile(user):
    """
    Every Professional, Recruiter and Trainer uses one shared
    ProfessionalProfile for experience, education, skills, etc.
    """
    profile, _ = ProfessionalProfile.objects.get_or_create(
        user=user
    )
    return profile


def _get_role_profile(user):
    if user.role == User.Role.RECRUITER:
        profile, _ = RecruiterProfile.objects.get_or_create(
            user=user
        )
        return profile

    if user.role == User.Role.TRAINER:
        profile, _ = TrainerProfile.objects.get_or_create(
            user=user
        )
        return profile

    return None


def _profile_context(profile, is_owner=False):
    return {
        "profile": profile,
        "is_owner": is_owner,
        "role_label": profile.user.get_role_display(),
        "experiences": profile.experiences.all(),
        "education": profile.education.all(),
        "skills": profile.profile_skills.select_related("skill").all(),
        "certifications": profile.certifications.all(),
        "projects": profile.projects.all(),
        "languages": profile.languages.all(),
    }


# =========================================================
# HOME
# =========================================================

def home(request):
    return render(request, "core/home.html")


# =========================================================
# REGISTRATION
# =========================================================

def register_role(request, role):
    role_map = {
        "professional": User.Role.PROFESSIONAL,
        "recruiter": User.Role.RECRUITER,
        "trainer": User.Role.TRAINER,
    }

    # Resolve the registration URL for the selected role.
    registration_urls = {
        "professional": "core:register_professional",
        "recruiter": "core:register_recruiter",
        "trainer": "core:register_trainer",
    }

    if role not in role_map:
        return redirect("core:home")

    selected_role = role_map[role]

    
    if request.method == "POST":
        form = RegistrationForm(
            request.POST,
            role=selected_role,
        )

        if form.is_valid():
            try:
                with transaction.atomic():
                    user = form.save()
                    sent = _send_otp(user, REG, request)

                    if not sent:
                        raise RuntimeError(
                            "Unable to send registration OTP."
                        )

            except Exception:
                messages.error(
                    request,
                    "Registration failed. Please check your email settings "
                    "and try again.",
                )
                return redirect(registration_urls[role])

            request.session["pending_registration_user_id"] = user.pk

            messages.success(
                request,
                "Your account and profile have been created. "
                "Verify your email to continue.",
            )

            return redirect("core:verify_registration")

    else:
        form = RegistrationForm(role=selected_role)

    return render(
        request,
        "core/auth/register.html",
        {
            "form": form,
            "role_label": selected_role.label,
        },
    )


from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render

from .forms import RegistrationForm
from .models import (
    User,
    ProfessionalProfile,
    TrainerProfile,
)


def is_platform_admin(user):
    return (
        user.is_authenticated
        and (
            user.is_superuser
            or user.role == User.Role.SUPERUSER
        )
    )


@login_required
def admin_create_trainer(request):
    if not is_platform_admin(request.user):
        messages.error(request, "Permission denied.")
        return redirect("core:dashboard")

    if request.method == "POST":
        form = RegistrationForm(
            request.POST,
            role=User.Role.TRAINER,
        )

        if form.is_valid():
            with transaction.atomic():
                trainer = form.save()

                trainer.role = User.Role.TRAINER
                trainer.is_admin_created_trainer = True
                trainer.is_active = True
                trainer.is_approved = True
                trainer.email_verified = True
                trainer.save()

                ProfessionalProfile.objects.get_or_create(
                    user=trainer
                )

                TrainerProfile.objects.get_or_create(
                    user=trainer
                )

            messages.success(
                request,
                "Trainer account created with unlimited course access."
            )
            return redirect("core:dashboard")

    else:
        form = RegistrationForm(role=User.Role.TRAINER)

    return render(
        request,
        "core/auth/admin_create_trainer.html",
        {"form": form},
    )
    

# =========================================================
# SUPERUSER REGISTRATION
# Supports multiple superuser accounts
# Requires secret registration key + email OTP
# =========================================================

def superuser_register(request):

    form = RegistrationForm(
        request.POST or None,
        role=User.Role.SUPERUSER,
    )

    if request.method == "POST":

        entered_key = request.POST.get(
            "registration_key",
            ""
        ).strip()

        actual_key = getattr(
            settings,
            "SUPERUSER_REGISTRATION_KEY",
            "",
        )

        # -------------------------------------------------
        # 1. Check whether registration key is configured
        # -------------------------------------------------

        if not actual_key:

            form.add_error(
                None,
                "Superuser registration is currently unavailable. "
                "Please contact the platform owner."
            )

        # -------------------------------------------------
        # 2. Validate registration key
        # -------------------------------------------------

        elif not secrets.compare_digest(
            entered_key,
            actual_key,
        ):

            form.add_error(
                None,
                "Invalid superuser registration key."
            )

        # -------------------------------------------------
        # 3. Validate registration form
        # -------------------------------------------------

        elif form.is_valid():

            user = None

            try:

                with transaction.atomic():

                    # Create user without activating privileges.
                    user = form.save(commit=False)

                    user.role = User.Role.SUPERUSER

                    user.is_active = False
                    user.is_approved = False
                    user.email_verified = False

                    user.is_staff = False
                    user.is_superuser = False

                    user.save()

                    # Use existing registration OTP system.
                    sent = _send_otp(
                        user,
                        REG,
                        request
                    )

                    if not sent:

                        raise RuntimeError(
                            "Unable to send registration OTP."
                        )

                # Save pending registration in session.
                request.session[
                    "pending_registration_user_id"
                ] = user.pk

                messages.success(
                    request,
                    "Superuser account created successfully. "
                    "Please verify your email using the OTP."
                )

                return redirect(
                    "core:verify_registration"
                )

            except Exception:

                # Remove incomplete account if OTP delivery fails.
                if user and user.pk:
                    user.delete()

                messages.error(
                    request,
                    "Registration failed or OTP could not be sent. "
                    "Please check your email settings and try again."
                )

    return render(
        request,
        "core/auth/superuser_register.html",
        {
            "form": form,
            "role_label": "Superuser",
        },
    )

# =========================================================
# REGISTRATION EMAIL OTP VERIFICATION
# =========================================================

def verify_registration(request):

    uid = request.session.get(
        "pending_registration_user_id"
    )

    if not uid:
        return redirect("core:home")

    user = get_object_or_404(
        User,
        pk=uid
    )

    form = OTPForm(request.POST or None)

    if request.method == "POST" and form.is_valid():

        code = form.cleaned_data["code"]

        if _verify_otp(user, REG, code):

            # ---------------------------------------------
            # Activate verified account
            # ---------------------------------------------

            user.email_verified = True
            user.is_active = True

            # ---------------------------------------------
            # SUPERUSER ACTIVATION
            # ---------------------------------------------

            if user.role == User.Role.SUPERUSER:

                user.is_approved = True
                user.is_staff = True
                user.is_superuser = True

            # ---------------------------------------------
            # NORMAL ROLE ACTIVATION
            # ---------------------------------------------

            elif user.role in (
                User.Role.PROFESSIONAL,
                User.Role.RECRUITER,
                User.Role.TRAINER,
            ):

                user.is_approved = True

            user.save(
                update_fields=[
                    "email_verified",
                    "is_active",
                    "is_approved",
                    "is_staff",
                    "is_superuser",
                ]
            )

            # ---------------------------------------------
            # CREATE PROFILES FOR NORMAL USERS
            # ---------------------------------------------

            if user.role != User.Role.SUPERUSER:

                _get_shared_profile(user)

                if user.role == User.Role.RECRUITER:

                    RecruiterProfile.objects.get_or_create(
                        user=user
                    )

                elif user.role == User.Role.TRAINER:

                    TrainerProfile.objects.get_or_create(
                        user=user
                    )

            # ---------------------------------------------
            # CLEAR PENDING REGISTRATION SESSION
            # ---------------------------------------------

            request.session.pop(
                "pending_registration_user_id",
                None,
            )

            messages.success(
                request,
                "Email verified successfully. "
                "Your account is approved. You can now log in."
            )

            return redirect("core:login")

        else:

            form.add_error(
                "code",
                "Invalid or expired verification code."
            )

    return render(
        request,
        "core/auth/verify_otp.html",
        {
            "form": form,
            "purpose": "registration",
        },
    )


@require_POST
def resend_registration_otp(request):
    uid = request.session.get("pending_registration_user_id")

    if not uid:
        return redirect("core:home")

    user = get_object_or_404(User, pk=uid)

    try:
        sent = _send_otp(user, REG, request)

        if sent:
            messages.success(request, "Verification code sent.")
        else:
            messages.warning(
                request,
                "Please wait 60 seconds before requesting another code.",
            )

    except Exception:
        messages.error(request, "Unable to send email.")

    return redirect("core:verify_registration")


# =========================================================
# LOGIN
# =========================================================

def login_view(request):
    if request.user.is_authenticated:
        return redirect("core:dashboard")

    form = LoginForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        identifier = form.cleaned_data["identifier"].strip()

        candidate = (
            User.objects.filter(email__iexact=identifier).first()
            or User.objects.filter(username__iexact=identifier).first()
            or User.objects.filter(phone=identifier).first()
        )

        user = (
            authenticate(
                request,
                username=candidate.username,
                password=form.cleaned_data["password"],
            )
            if candidate
            else None
        )

        if not user:
            messages.error(request, "Invalid login credentials.")

        elif not user.email_verified:
            messages.error(
                request,
                "Please verify your email before logging in.",
            )

        elif not user.is_active or not user.is_approved:
            messages.error(
                request,
                "Your account is inactive or awaiting approval.",
            )

        else:
            try:
                sent = _send_otp(user, LOGIN_OTP, request)

                if sent:
                    request.session["pending_login_user_id"] = user.pk
                    return redirect("core:verify_login")

                messages.warning(
                    request,
                    "Please wait 60 seconds before requesting another login OTP.",
                )

            except Exception:
                messages.error(
                    request,
                    "Unable to send login OTP. Please try again later.",
                )

    return render(
        request,
        "core/auth/login.html",
        {"form": form},
    )


def verify_login(request):
    uid = request.session.get("pending_login_user_id")

    if not uid:
        return redirect("core:login")

    user = get_object_or_404(User, pk=uid)
    form = OTPForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        if (
            not user.is_active
            or not user.is_approved
            or not user.email_verified
        ):
            request.session.pop("pending_login_user_id", None)
            messages.error(
                request,
                "Your account is inactive, unverified, or awaiting approval.",
            )
            return redirect("core:login")

        if _verify_otp(user, LOGIN_OTP, form.cleaned_data["code"]):
            request.session.pop("pending_login_user_id", None)
            login(request, user)
            return redirect("core:dashboard")

        form.add_error(
            "code",
            "Invalid or expired login code.",
        )

    return render(
        request,
        "core/auth/verify_otp.html",
        {
            "form": form,
            "purpose": "login",
        },
    )


@require_POST
def resend_login_otp(request):
    uid = request.session.get("pending_login_user_id")

    if not uid:
        return redirect("core:login")

    user = get_object_or_404(User, pk=uid)

    try:
        sent = _send_otp(user, LOGIN_OTP, request)

        if sent:
            messages.success(request, "Login verification code sent.")
        else:
            messages.warning(
                request,
                "Wait 60 seconds before requesting another code.",
            )

    except Exception:
        messages.error(request, "Unable to send login OTP.")

    return redirect("core:verify_login")


# =========================================================
# LOGOUT
# =========================================================

@login_required
@require_POST
def logout_view(request):
    logout(request)
    return redirect("core:home")


# =========================================================
# ROLE DASHBOARDS
# =========================================================


@login_required
def dashboard(request):
    user = request.user

    # Recent shared-feed posts are available on every dashboard.
    dashboard_posts = _feed_posts_for_user(user)[:10]

    social_context = {
        "dashboard_posts": dashboard_posts,
        "pending_connection_count": ConnectionRequest.objects.filter(
            recipient=user,
            status=ConnectionRequest.Status.PENDING,
        ).count(),
        "unread_notification_count": FeedNotification.objects.filter(
            recipient=user,
            is_read=False,
        ).count(),
    }

    if user.role == User.Role.SUPERUSER or user.is_superuser:
        return render(
            request,
            "core/dashboards/superuser.html",
            social_context,
        )

    profile = _get_shared_profile(user)
    context = _profile_context(profile, is_owner=True)
    context.update(social_context)
    context["profile_completion"] = calculate_profile_completion(user)
    is_premium = is_professional_premium(user)
    profile_view_records = profile.views.select_related("viewer").order_by("-viewed_at")
    contact_view_records = profile.contact_views.select_related("viewer").order_by("-viewed_at")
    context["profile_views"] = profile.views.count()
    context["contact_views"] = profile.contact_views.count()
    context["profile_view_records"] = profile_view_records if is_premium else profile_view_records[:3]
    context["contact_view_records"] = contact_view_records if is_premium else contact_view_records[:3]
    context["is_premium"] = is_premium
    context["analytics_locked"] = not is_premium

    if user.role == User.Role.PROFESSIONAL:
        return render(
            request,
            "core/dashboards/professional.html",
            context,
        )

    if user.role == User.Role.RECRUITER:
        context["role_profile"] = _get_role_profile(user)
        return render(
            request,
            "core/dashboards/recruiter.html",
            context,
        )

    if user.role == User.Role.TRAINER:
        context["role_profile"] = _get_role_profile(user)
        return render(
            request,
            "core/dashboards/trainer.html",
            context,
        )

    return HttpResponseForbidden("Role not configured.")


# =========================================================
# SHARED PROFILE EDITING
# =========================================================

@login_required
def my_profile(request):
    profile = _get_shared_profile(request.user)

    form = ProfessionalProfileForm(
        request.POST or None,
        request.FILES or None,
        instance=profile,
    )

    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile updated successfully.")
        return redirect("core:my_profile")

    context = {
        "form": form,
        "profile": profile,
        "role_label": request.user.get_role_display(),
        "profile_completion": calculate_profile_completion(request.user),
        "is_premium": is_professional_premium(request.user),
    }

    return render(
        request,
        "core/profiles/edit.html",
        context,
    )



@login_required
def public_profile(request, username):
    profile = get_object_or_404(
        ProfessionalProfile.objects.select_related("user"),
        user__username=username,
    )

    is_owner = profile.user_id == request.user.id
    is_superuser = (
        request.user.is_superuser
        or request.user.role == User.Role.SUPERUSER
    )

    # Check profile visibility.
    if not is_owner and not is_superuser:
        visibility = profile.profile_visibility

        if visibility == "PUBLIC":
            can_view = True

        elif visibility == "SIGNED_IN":
            can_view = request.user.is_authenticated

        elif visibility == "RECRUITERS":
            can_view = (
                request.user.is_authenticated
                and request.user.role == User.Role.RECRUITER
            )

        elif visibility == "PRIVATE":
            can_view = False

        else:
            # Unknown or legacy visibility values are denied.
            can_view = False

        if not can_view:
            return HttpResponseForbidden(
                "You don't have permission to view this profile."
            )

    # Track profile views only when another user views the profile.
    if not is_owner and profile.profile_views_enabled:
        ProfileView.objects.create(profile=profile, viewer=request.user)

    context = _profile_context(profile, is_owner=is_owner)

    # Show the badge based on the profile owner's active subscription.
    context["premium_active"] = is_professional_premium(profile.user)

    # Only the profile owner should receive their private analytics.
    if is_owner:
        is_premium = is_professional_premium(request.user)

        view_records = (
            profile.views
            .select_related("viewer")
            .order_by("-viewed_at")
        )
        contact_records = (
            profile.contact_views
            .select_related("viewer")
            .order_by("-viewed_at")
        )

        context["profile_view_records"] = (
            view_records if is_premium else view_records[:3]
        )
        context["contact_view_records"] = (
            contact_records if is_premium else contact_records[:3]
        )
        context["profile_views_total"] = profile.views.count()
        context["contact_views_total"] = profile.contact_views.count()
        context["is_premium"] = is_premium
        context["analytics_locked"] = not is_premium
        if is_owner:
            view_records = profile.views.select_related("viewer").order_by("-viewed_at")
            contact_records = profile.contact_views.select_related("viewer").order_by("-viewed_at")
            context["profile_view_records"] = view_records if is_premium else view_records[:3]
            context["contact_view_records"] = contact_records if is_premium else contact_records[:3]
            context["profile_views_total"] = profile.views.count()
            context["contact_views_total"] = profile.contact_views.count()
            context["is_premium"] = is_premium
            context["analytics_locked"] = not is_premium

    # Include recruiter-specific profile details.
    if profile.user.role == User.Role.RECRUITER:
        context["role_profile"] = getattr(
            profile.user,
            "recruiter_profile",
            None,
        )

    # Include trainer-specific profile details.
    elif profile.user.role == User.Role.TRAINER:
        context["role_profile"] = getattr(
            profile.user,
            "trainer_profile",
            None,
        )

    return render(
        request,
        "core/profiles/detail.html",
        context,
    )



# =========================================================
# CONTACT DETAILS
# =========================================================

@login_required
@require_POST
def view_contact(request, username):
    profile = get_object_or_404(
        ProfessionalProfile.objects.select_related("user"),
        user__username=username,
    )

    if profile.user_id == request.user.id:
        return redirect("core:public_profile", username=username)
    if not can_view_profile(request.user, profile):
        return HttpResponseForbidden("You don't have permission to view this profile.")

    # Viewing another person's contact details is governed by profile visibility;
    # Premium gates the owner's analytics, not the visitor's ability to view them.
    ContactView.objects.create(profile=profile, viewer=request.user)
    return render(request, "core/profiles/contact.html", {"profile": profile})


# =========================================================
# ADD / EDIT PROFILE SECTIONS
# =========================================================

@login_required
def edit_section(request, section, pk=None):
    profile = _get_shared_profile(request.user)

    if section == "skill":
        obj = (
            get_object_or_404(
                ProfileSkill,
                pk=pk,
                profile=profile,
            )
            if pk
            else None
        )

        form = ProfileSkillForm(
            request.POST or None,
            instance=obj,
        )

        if request.method == "POST" and form.is_valid():
            skill_name = form.cleaned_data["skill_name"].strip()

            skill, _ = Skill.objects.get_or_create(
                name=skill_name,
            )

            profile_skill = form.save(commit=False)
            profile_skill.profile = profile
            profile_skill.skill = skill

            try:
                profile_skill.save()
            except IntegrityError:
                form.add_error(
                    None,
                    "This skill already exists in your profile.",
                )
            else:
                messages.success(request, "Skill saved successfully.")
                return redirect("core:my_profile")

        return render(
            request,
            "core/profiles/section_form.html",
            {
                "form": form,
                "section": "Skill",
            },
        )

    section_config = {
        "experience": (Experience, ExperienceForm),
        "education": (Education, EducationForm),
        "certification": (Certification, CertificationForm),
        "project": (Project, ProjectForm),
    }

    if section not in section_config:
        messages.error(request, "Unknown profile section.")
        return redirect("core:my_profile")

    model, form_class = section_config[section]

    obj = (
        get_object_or_404(
            model,
            pk=pk,
            profile=profile,
        )
        if pk
        else None
    )

    form = form_class(
        request.POST or None,
        instance=obj,
    )

    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.profile = profile
        item.save()

        messages.success(
            request,
            f"{section.title()} saved successfully.",
        )
        return redirect("core:my_profile")

    return render(
        request,
        "core/profiles/section_form.html",
        {
            "form": form,
            "section": section.title(),
        },
    )


@login_required
@require_POST
def delete_section(request, section, pk):
    profile = _get_shared_profile(request.user)

    model_map = {
        "experience": Experience,
        "education": Education,
        "certification": Certification,
        "project": Project,
        "skill": ProfileSkill,
    }

    model = model_map.get(section)

    if model is None:
        return redirect("core:my_profile")

    item = get_object_or_404(
        model,
        pk=pk,
        profile=profile,
    )

    item.delete()

    messages.success(
        request,
        f"{section.title()} removed successfully.",
    )

    return redirect("core:my_profile")


# =========================================================
# RECRUITER / TRAINER PROFILE EDITING
# =========================================================

@login_required
def role_profile_edit(request):
    user = request.user
    shared_profile = _get_shared_profile(user)

    if user.role == User.Role.RECRUITER:
        role_profile, _ = RecruiterProfile.objects.get_or_create(
            user=user,
        )
        form_class = RecruiterProfileForm
        title = "Recruiter profile"

    elif user.role == User.Role.TRAINER:
        role_profile, _ = TrainerProfile.objects.get_or_create(
            user=user,
        )
        form_class = TrainerProfileForm
        title = "Trainer profile"

    else:
        return redirect("core:my_profile")

    form = form_class(
        request.POST or None,
        instance=role_profile,
    )

    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{title} updated successfully.")
        return redirect("core:my_profile")

    return render(
        request,
        "core/profiles/role_edit.html",
        {
            "form": form,
            "title": title,
            "profile": shared_profile,
            "role_profile": role_profile,
        },
    )


# =========================================================
# PEOPLE DIRECTORY
# =========================================================

def can_view_profile(viewer, profile):
    # The profile owner can always view their own profile.
    if viewer.is_authenticated and viewer.pk == profile.user_id:
        return True

    # Platform superusers can moderate all profiles.
    if viewer.is_authenticated and (
        viewer.is_superuser
        or viewer.role == User.Role.SUPERUSER
    ):
        return True

    visibility = profile.profile_visibility

    if visibility == "PUBLIC":
        return True

    if visibility == "SIGNED_IN":
        return viewer.is_authenticated

    if visibility == "RECRUITERS":
        return (
            viewer.is_authenticated
            and viewer.role == User.Role.RECRUITER
        )

    if visibility == "PRIVATE":
        return False

    # Fail closed if an unexpected value is stored.
    return False




@login_required
def people_directory(request):
    now = timezone.now()

    active_premium = ProfessionalPremiumSubscription.objects.filter(
        user_id=OuterRef("user_id"),
        status=ProfessionalPremiumSubscription.Status.ACTIVE,
        starts_at__lte=now,
        ends_at__gt=now,
    )

    profiles = (
        ProfessionalProfile.objects
        .select_related("user")
        .annotate(is_premium_member=Exists(active_premium))
        .exclude(user=request.user)
        .exclude(user__is_superuser=True)
        .exclude(user__role=User.Role.SUPERUSER)
    )

    # Profile visibility permissions
    if not (
        request.user.is_superuser
        or request.user.role == User.Role.SUPERUSER
    ):
        if request.user.role == User.Role.RECRUITER:
            profiles = profiles.filter(
                Q(profile_visibility="PUBLIC")
                | Q(profile_visibility="SIGNED_IN")
                | Q(profile_visibility="RECRUITERS")
            )
        else:
            profiles = profiles.filter(
                Q(profile_visibility="PUBLIC")
                | Q(profile_visibility="SIGNED_IN")
            )

    # Search
    query = request.GET.get("q", "").strip()

    if query:
        profiles = profiles.filter(
            Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(headline__icontains=query)
            | Q(about__icontains=query)
            | Q(location__icontains=query)
            | Q(industry__icontains=query)
            | Q(profile_skills__skill__name__icontains=query)
        ).distinct()

    # Pagination
    page = Paginator(profiles, 20).get_page(
        request.GET.get("page")
    )

    return render(
        request,
        "core/profiles/directory.html",
        {
            "page": page,
            "query": query,
        },
    )


# =========================================================
# CHANGE PASSWORD — AUTHENTICATED USERS
# =========================================================

@login_required
def change_password(request):
    form = ChangePasswordForm(
        request.POST or None,
        user=request.user,
    )

    if request.method == "POST" and form.is_valid():
        request.user.set_password(
            form.cleaned_data["new_password1"]
        )
        request.user.save(update_fields=["password"])

        # Keep the current user logged in after password change.
        update_session_auth_hash(request, request.user)

        messages.success(
            request,
            "Your password has been changed successfully.",
        )
        return redirect("core:dashboard")

    return render(
        request,
        "core/auth/change_password.html",
        {"form": form},
    )


# =========================================================
# FORGOT PASSWORD — REQUEST EMAIL OTP
# =========================================================

def forgot_password(request):
    if request.user.is_authenticated:
        return redirect("core:change_password")

    form = ForgotPasswordForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].strip().lower()

        user = User.objects.filter(
            email__iexact=email,
            is_active=True,
            email_verified=True,
        ).first()

        # Do not reveal whether the email belongs to an account.
        if user:
            try:
                sent = _send_otp(
                    user,
                    EmailOTP.Purpose.PASSWORD_RESET,
                    request,
                )

                if sent:
                    request.session[
                        "pending_password_reset_user_id"
                    ] = user.pk

                    request.session[
                        "password_reset_requested_at"
                    ] = timezone.now().isoformat()

                else:
                    messages.warning(
                        request,
                        "If an eligible account exists for that email, please wait before requesting another code.",
                    )
                    return redirect("core:forgot_password")

            except Exception:
                messages.error(
                    request,
                    "We could not send the verification email. Please try again later.",
                )
                return render(
                    request,
                    "core/auth/forgot_password.html",
                    {"form": form},
                )

        messages.success(
            request,
            "If an eligible account exists for that email, a password reset code will be sent.",
        )

        return redirect("core:reset_password")

    return render(
        request,
        "core/auth/forgot_password.html",
        {"form": form},
    )


# =========================================================
# RESET PASSWORD — VERIFY OTP AND SAVE NEW PASSWORD
# =========================================================

def reset_password(request):
    if request.user.is_authenticated:
        return redirect("core:change_password")

    uid = request.session.get(
        "pending_password_reset_user_id"
    )

    if not uid:
        messages.info(
            request,
            "Request a password reset code first.",
        )
        return redirect("core:forgot_password")

    user = User.objects.filter(
        pk=uid,
        is_active=True,
        email_verified=True,
    ).first()

    if not user:
        request.session.pop(
            "pending_password_reset_user_id",
            None,
        )
        return redirect("core:forgot_password")

    form = ResetPasswordForm(
        request.POST or None,
        user=user,
    )

    if request.method == "POST" and form.is_valid():
        # Verify the OTP before changing the password.
        valid_otp = _verify_otp(
            user,
            EmailOTP.Purpose.PASSWORD_RESET,
            form.cleaned_data["code"],
        )

        if not valid_otp:
            form.add_error(
                "code",
                "The verification code is invalid, expired, or has reached its attempt limit.",
            )
        else:
            user.set_password(
                form.cleaned_data["new_password1"]
            )
            user.save(update_fields=["password"])

            # Consume any other active reset OTPs.
            EmailOTP.objects.filter(
                user=user,
                purpose=EmailOTP.Purpose.PASSWORD_RESET,
                consumed_at__isnull=True,
            ).update(consumed_at=timezone.now())

            request.session.pop(
                "pending_password_reset_user_id",
                None,
            )
            request.session.pop(
                "password_reset_requested_at",
                None,
            )

            messages.success(
                request,
                "Your password has been reset. Please log in with your new password.",
            )
            return redirect("core:login")

    return render(
        request,
        "core/auth/reset_password.html",
        {"form": form},
    )



@login_required
def company_create(request):
    # Only recruiters can create company pages.
    if request.user.role != User.Role.RECRUITER:
        messages.error(
            request,
            "Only recruiter accounts can create company pages.",
        )
        return redirect("core:dashboard")

    if request.method == "POST":
        form = CompanyForm(request.POST, request.FILES)

        if form.is_valid():
            try:
                with transaction.atomic():
                    company_name = form.cleaned_data["name"].strip()

                    # Prevent obvious duplicate company pages.
                    existing_company = Company.objects.filter(
                        name__iexact=company_name,
                        is_active=True,
                    ).first()

                    if existing_company:
                        messages.warning(
                            request,
                            "A company with this name already exists. "
                            "Please find the existing company and request "
                            "to join it instead.",
                        )
                        return redirect(
                            "core:company_detail",
                            slug=existing_company.slug,
                        )

                    # Create the company.
                    company = form.save(commit=False)
                    company.name = company_name
                    company.created_by = request.user
                    company.save()

                    # Make the creator the first Company Admin.
                    CompanyMembership.objects.create(
                        company=company,
                        user=request.user,
                        role=CompanyMembership.Role.ADMIN,
                        can_edit_company=True,
                        can_manage_members=True,
                        can_manage_jobs=True,
                        can_manage_billing=True,
                        is_active=True,
                    )

                    # Ensure a Free plan exists.
                    free_plan, _ = JobPlan.objects.get_or_create(
                        code="free",
                        defaults={
                            "name": "Free",
                            "description": (
                                "Starter plan for occasional hiring."
                            ),
                            "price": 0,
                            "currency": "INR",
                            "billing_period_days": 30,
                            "active_job_slots": 1,
                            "is_free": True,
                            "is_active": True,
                        },
                    )

                    # Don't attach a disabled or incorrectly configured plan.
                    if not free_plan.is_active or not free_plan.is_free:
                        raise ValueError(
                            "The Free plan must be active and marked as free."
                        )

                    now = timezone.now()

                    CompanySubscription.objects.create(
                        company=company,
                        plan=free_plan,
                        status=CompanySubscription.Status.ACTIVE,
                        starts_at=now,
                        ends_at=now + timedelta(
                            days=free_plan.billing_period_days
                        ),
                    )

                messages.success(
                    request,
                    "Company page created successfully! "
                    "You are now its Company Admin.",
                )

                return redirect(
                    "core:company_detail",
                    slug=company.slug,
                )

            except Exception:
                # Log the real exception in your server logs.
                import logging

                logging.getLogger(__name__).exception(
                    "Failed to create company for user_id=%s",
                    request.user.pk,
                )

                messages.error(
                    request,
                    "We couldn't create the company page. "
                    "Please try again or contact support.",
                )

    else:
        form = CompanyForm()

    return render(
        request,
        "core/companies/company_form.html",
        {
            "form": form,
            "page_title": "Create company",
        },
    )



def company_directory(request):
    query = request.GET.get("q", "").strip()
    companies = Company.objects.filter(is_active=True)

    if query:
        companies = companies.filter(
            Q(name__icontains=query)
            | Q(industry__icontains=query)
            | Q(headquarters__icontains=query)
        )

    return render(
        request,
        "core/companies/directory.html",
        {"companies": companies, "query": query},
    )



def company_detail(request, slug):
    company = get_object_or_404(
        Company,
        slug=slug,
        is_active=True,
    )

    jobs = company.jobs.filter(
        status=JobPosting.Status.PUBLISHED,
        company__subscriptions__status=CompanySubscription.Status.ACTIVE,
        company__subscriptions__starts_at__lte=timezone.now(),
        company__subscriptions__ends_at__gt=timezone.now(),
    ).distinct().order_by("-published_at")

    
    company_posts = (
        _feed_posts_for_user(request.user)
        .filter(company=company)
        [:10]
    )


    membership = None
    join_request = None
    is_following_company = False

    if request.user.is_authenticated:
        membership = active_membership(request.user, company)

        join_request = CompanyJoinRequest.objects.filter(
            company=company,
            user=request.user,
            status=CompanyJoinRequest.Status.PENDING,
        ).first()

        is_following_company = CompanyFollow.objects.filter(
            company=company,
            user=request.user,
        ).exists()

    # Do not expose restricted member profiles on a public company page.
    members = CompanyMembership.objects.filter(
        company=company,
        is_active=True,
    ).select_related(
        "user",
        "user__professional_profile",
    )

    if not request.user.is_authenticated:
        members = members.filter(
            user__professional_profile__profile_visibility="PUBLIC"
        )
    elif not (
        request.user.is_superuser
        or request.user.role == User.Role.SUPERUSER
    ):
        allowed = ["PUBLIC", "SIGNED_IN"]
        if request.user.role == User.Role.RECRUITER:
            allowed.append("RECRUITERS")

        members = members.filter(
            user__professional_profile__profile_visibility__in=allowed
        )

    return render(
        request,
        "core/companies/detail.html",
        {
            "company": company,
            "jobs": jobs,
            "membership": membership,
            "join_request": join_request,
            "company_posts": company_posts,
            "company_members": members,
            "is_following_company": is_following_company,
        },
    )


@login_required
def my_companies(request):
    memberships = (
        CompanyMembership.objects.filter(
            user=request.user,
            is_active=True,
            company__is_active=True,
        )
        .select_related("company")
        .order_by("company__name")
    )
    return render(
        request,
        "core/companies/my_companies.html",
        {"memberships": memberships},
    )


@login_required
def company_edit(request, slug):
    company = get_object_or_404(Company, slug=slug, is_active=True)
    membership = active_membership(request.user, company)

    if not membership or not (
        membership.role == CompanyMembership.Role.ADMIN
        or membership.can_edit_company
    ):
        return HttpResponseForbidden("You cannot edit this company.")

    if request.method == "POST":
        form = CompanyForm(request.POST, request.FILES, instance=company)
        if form.is_valid():
            form.save()
            messages.success(request, "Company page updated.")
            return redirect("core:company_detail", slug=company.slug)
    else:
        form = CompanyForm(instance=company)

    return render(
        request,
        "core/companies/company_form.html",
        {"form": form, "company": company, "page_title": "Edit company"},
    )


@login_required
@require_POST
def company_request_join(request, slug):
    company = get_object_or_404(Company, slug=slug, is_active=True)

    if request.user.role != User.Role.RECRUITER:
        messages.error(request, "Only recruiter accounts can request company membership.")
        return redirect("core:company_detail", slug=slug)

    if active_membership(request.user, company):
        messages.info(request, "You already belong to this company.")
        return redirect("core:company_detail", slug=slug)

    form = CompanyJoinRequestForm(request.POST)
    if form.is_valid():
        CompanyJoinRequest.objects.update_or_create(
            company=company,
            user=request.user,
            status=CompanyJoinRequest.Status.PENDING,
            defaults={"message": form.cleaned_data.get("message", "")},
        )
        messages.success(request, "Your join request has been submitted.")
    else:
        messages.error(request, "Please check your request and try again.")

    return redirect("core:company_detail", slug=slug)


@login_required
def company_join_requests(request, slug):
    company = get_object_or_404(Company, slug=slug, is_active=True)

    if not can_manage_members(request.user, company):
        return HttpResponseForbidden("You cannot manage company membership.")

    join_requests = (
        CompanyJoinRequest.objects.filter(
            company=company,
            status=CompanyJoinRequest.Status.PENDING,
        )
        .select_related("user")
        .order_by("created_at")
    )

    return render(
        request,
        "core/companies/join_requests.html",
        {"company": company, "join_requests": join_requests},
    )


@login_required
@require_POST
@transaction.atomic
def company_review_join_request(request, slug, request_id, decision):
    company = get_object_or_404(Company, slug=slug, is_active=True)

    if not can_manage_members(request.user, company):
        return HttpResponseForbidden("You cannot manage company membership.")

    join_request = get_object_or_404(
        CompanyJoinRequest.objects.select_for_update(),
        pk=request_id,
        company=company,
        status=CompanyJoinRequest.Status.PENDING,
    )

    if decision == "approve":
        if join_request.user.role != User.Role.RECRUITER:
            messages.error(request, "Only recruiter accounts can join as recruiters.")
            return redirect("core:company_join_requests", slug=slug)

        CompanyMembership.objects.get_or_create(
            company=company,
            user=join_request.user,
            defaults={
                "role": CompanyMembership.Role.RECRUITER,
                "can_manage_jobs": True,
                "is_active": True,
            },
        )
        join_request.status = CompanyJoinRequest.Status.APPROVED
        messages.success(request, "Recruiter added to the company.")

    elif decision == "reject":
        join_request.status = CompanyJoinRequest.Status.REJECTED
        messages.success(request, "Join request rejected.")
    else:
        return redirect("core:company_join_requests", slug=slug)

    join_request.reviewed_by = request.user
    join_request.reviewed_at = timezone.now()
    join_request.save(update_fields=["status", "reviewed_by", "reviewed_at"])

    return redirect("core:company_join_requests", slug=slug)


@login_required
def company_invite_member(request, slug):
    company = get_object_or_404(Company, slug=slug, is_active=True)

    if not can_manage_members(request.user, company):
        return HttpResponseForbidden("You cannot invite company members.")

    if request.method == "POST":
        form = CompanyInviteForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data["email"].strip().lower()
            role = form.cleaned_data["role"]

            existing_user = User.objects.filter(
                email__iexact=email,
                role=User.Role.RECRUITER,
                email_verified=True,
                is_active=True,
                is_approved=True,
            ).first()

            if existing_user and active_membership(existing_user, company):
                messages.info(request, "This recruiter is already a company member.")
                return redirect("core:company_members", slug=slug)

            invitation = CompanyInvitation.objects.create(
                company=company,
                email=email,
                role=role,
                invited_by=request.user,
                expires_at=timezone.now() + timedelta(days=7),
            )
            invitation_url = request.build_absolute_uri(
                redirect("core:company_accept_invitation", token=invitation.token).url
            )

            try:
                send_mail(
                    subject=f"Invitation to join {company.name} on RBiteZone",
                    message=(
                        f"You have been invited to join {company.name} on RBiteZone.\n\n"
                        f"Sign in using {email} and open this link:\n{invitation_url}\n\n"
                        "This invitation expires in 7 days."
                    ),
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[email],
                    fail_silently=False,
                )
            except Exception:
                invitation.delete()
                messages.error(request, "Invitation email could not be sent.")
                return redirect("core:company_invite_member", slug=slug)

            messages.success(request, f"Invitation sent to {email}.")
            return redirect("core:company_members", slug=slug)
    else:
        form = CompanyInviteForm()

    return render(
        request,
        "core/companies/invite_member.html",
        {"company": company, "form": form},
    )


@login_required
@transaction.atomic
def company_accept_invitation(request, token):
    invitation = get_object_or_404(
        CompanyInvitation.objects.select_for_update().select_related("company"),
        token=token,
    )

    if invitation.status != CompanyInvitation.Status.PENDING:
        messages.error(request, "This invitation is no longer available.")
        return redirect("core:my_companies")

    if invitation.expires_at <= timezone.now():
        invitation.status = CompanyInvitation.Status.EXPIRED
        invitation.save(update_fields=["status"])
        messages.error(request, "This invitation has expired.")
        return redirect("core:my_companies")

    if request.user.email.lower() != invitation.email.lower():
        return HttpResponseForbidden(
            "Sign in with the email address that received this invitation."
        )

    if request.user.role != User.Role.RECRUITER:
        messages.error(request, "Only recruiter accounts can accept company invitations.")
        return redirect("core:my_companies")

    CompanyMembership.objects.update_or_create(
        company=invitation.company,
        user=request.user,
        defaults={
            "role": invitation.role,
            "is_active": True,
            "can_edit_company": False,
            "can_manage_members": False,
            "can_manage_jobs": invitation.role == CompanyMembership.Role.RECRUITER,
            "can_manage_billing": invitation.role == CompanyMembership.Role.BILLING_MANAGER,
        },
    )

    invitation.status = CompanyInvitation.Status.ACCEPTED
    invitation.save(update_fields=["status"])

    messages.success(request, f"You joined {invitation.company.name}.")
    return redirect("core:company_detail", slug=invitation.company.slug)


@login_required
def company_members(request, slug):
    company = get_object_or_404(Company, slug=slug, is_active=True)

    if not can_manage_members(request.user, company):
        return HttpResponseForbidden("You cannot manage company membership.")

    memberships = company.memberships.filter(
        is_active=True,
    ).select_related("user")

    return render(
        request,
        "core/companies/members.html",
        {"company": company, "memberships": memberships},
    )


@login_required
@require_POST
@transaction.atomic
def company_remove_member(request, slug, membership_id):
    company = get_object_or_404(Company, slug=slug, is_active=True)

    if not can_manage_members(request.user, company):
        return HttpResponseForbidden("You cannot manage company membership.")

    membership = get_object_or_404(
        CompanyMembership.objects.select_for_update(),
        pk=membership_id,
        company=company,
        is_active=True,
    )

    if membership.user_id == request.user.id:
        messages.error(request, "Use the transfer-administration workflow before removing yourself.")
        return redirect("core:company_members", slug=slug)

    if membership.role == CompanyMembership.Role.ADMIN:
        active_admins = CompanyMembership.objects.filter(
            company=company,
            role=CompanyMembership.Role.ADMIN,
            is_active=True,
        ).count()
        if active_admins <= 1:
            messages.error(request, "A company must have at least one active administrator.")
            return redirect("core:company_members", slug=slug)

    membership.is_active = False
    membership.save(update_fields=["is_active"])
    messages.success(request, "Company membership deactivated.")
    return redirect("core:company_members", slug=slug)


import re
from datetime import date

from django.utils import timezone

from .models import (
    User,
    ProfessionalProfile,
    RecruiterProfile,
    TrainerProfile,
)


def normalize_skills(value):
    """Convert strings, querysets or collections into normalized skill names."""

    if not value:
        return set()

    if isinstance(value, str):
        values = re.split(r"[,;\n|]", value)

    elif hasattr(value, "all"):
        values = list(value.all())

    elif isinstance(value, (list, tuple, set)):
        values = value

    else:
        values = [value]

    normalized = set()

    for item in values:
        if isinstance(item, str):
            name = item

        elif isinstance(item, dict):
            name = item.get("name") or item.get("skill") or ""

        else:
            skill_obj = getattr(item, "skill", item)
            name = getattr(skill_obj, "name", str(skill_obj))

        name = str(name or "").strip().casefold()

        if name:
            normalized.add(name)

    return normalized


def get_value(obj, field, default=None):
    """Read a field from either a dictionary or a Django model."""

    if isinstance(obj, dict):
        return obj.get(field, default)

    return getattr(obj, field, default)


def extract_profile_data(user):
    """
    Collect profile information for Professional, Recruiter and Trainer.
    Returns a dictionary that can safely be passed to calculate_job_match().
    """

    data = {
        "skills": set(),
        "headlines": "",
        "profile_text": "",
        "experience_years": 0,
    }

    # Shared professional profile
    profile = (
        ProfessionalProfile.objects
        .filter(user=user)
        .prefetch_related("profile_skills__skill", "experiences")
        .first()
    )

    if profile:
        data["skills"].update(
            normalize_skills(
                profile.profile_skills.values_list(
                    "skill__name",
                    flat=True,
                )
            )
        )

        data["headlines"] += " " + (profile.headline or "")

        data["profile_text"] += " ".join([
            profile.headline or "",
            profile.about or "",
            profile.professional_interests or "",
            profile.industry or "",
        ])

        total_months = 0

        for experience in profile.experiences.all():
            start = experience.start_date
            end = (
                experience.end_date
                if experience.end_date and not experience.is_current
                else timezone.localdate()
            )

            if start and end >= start:
                total_months += (
                    (end.year - start.year) * 12
                    + end.month - start.month
                )

            data["profile_text"] += " " + " ".join([
                experience.title or "",
                experience.company or "",
                experience.description or "",
            ])

        data["experience_years"] = round(total_months / 12, 1)

    # Recruiter-specific profile
    if user.role == User.Role.RECRUITER:
        recruiter = RecruiterProfile.objects.filter(user=user).first()

        if recruiter:
            data["headlines"] += " " + (recruiter.job_title or "")

            data["profile_text"] += " " + " ".join([
                getattr(recruiter, "full_name", "") or "",
                recruiter.job_title or "",
                getattr(recruiter, "company_name", "") or "",
                getattr(recruiter, "about", "") or "",
                getattr(recruiter, "hiring_specializations", "") or "",
                getattr(recruiter, "industries_hired_for", "") or "",
            ])

            data["experience_years"] = max(
                data["experience_years"],
                getattr(recruiter, "years_recruiting_experience", 0) or 0,
            )

    # Trainer-specific profile
    elif user.role == User.Role.TRAINER:
        trainer = TrainerProfile.objects.filter(user=user).first()

        if trainer:
            data["headlines"] += " " + (trainer.headline or "")

            data["profile_text"] += " " + " ".join([
                getattr(trainer, "full_name", "") or "",
                trainer.headline or "",
                getattr(trainer, "expertise", "") or "",
                getattr(trainer, "biography", "") or "",
                getattr(trainer, "specializations", "") or "",
                getattr(trainer, "teaching_approach", "") or "",
                getattr(trainer, "professional_experience", "") or "",
                getattr(trainer, "languages_taught_in", "") or "",
            ])

            data["experience_years"] = max(
                data["experience_years"],
                getattr(trainer, "years_experience", 0) or 0,
            )

    return data


def calculate_job_match(profile_data, job):
    """
    Calculate a heuristic relevance score between 0 and 100.

    Supports:
    - Profile data returned by extract_profile_data()
    - A Django profile object
    - Job dictionaries
    - JobPosting model instances

    Weighting:
        Skills: 50%
        Title relevance: 20%
        Profile/description relevance: 15%
        Experience: 15%
    """

    # Ensure profile_data is always a dictionary.
    if not isinstance(profile_data, dict):
        if hasattr(profile_data, "user"):
            profile_data = extract_profile_data(profile_data.user)
        else:
            profile_data = {
                "skills": normalize_skills(
                    getattr(profile_data, "skills", [])
                ),
                "headlines": getattr(profile_data, "headline", "") or "",
                "profile_text": getattr(profile_data, "about", "") or "",
                "experience_years": getattr(
                    profile_data, "experience_years", 0
                ) or 0,
            }

    candidate_skills = normalize_skills(
        profile_data.get("skills", set())
    )

    # Read job values from either dict or model.
    is_external = bool(get_value(job, "is_external", False))

    job_skills = (
        get_value(job, "skills_required", None)
        or get_value(job, "required_skills", None)
        or get_value(job, "skills", None)
    )

    required_skills = normalize_skills(job_skills)

    # Fallback for external jobs where explicit skills are unavailable.
    if is_external and not required_skills:
        description = str(
            get_value(job, "description", "") or ""
        ).casefold()

        required_skills = {
            skill for skill in candidate_skills
            if re.search(
                r"(?<!\w)" + re.escape(skill) + r"(?!\w)",
                description,
            )
        }

    matched_skills = sorted(candidate_skills & required_skills)
    missing_skills = sorted(required_skills - candidate_skills)

    # 1. Skills: 50 points
    if required_skills:
        skill_score = (
            len(matched_skills) / len(required_skills)
        ) * 50
    else:
        skill_score = 25

    # 2. Title/headline relevance: 20 points
    title = str(get_value(job, "title", "") or "").casefold()
    headline = str(profile_data.get("headlines", "") or "").casefold()

    title_words = {
        word for word in re.findall(r"[a-z0-9+#.]+", title)
        if len(word) > 2
    }

    headline_words = {
        word for word in re.findall(r"[a-z0-9+#.]+", headline)
        if len(word) > 2
    }

    title_score = (
        len(title_words & headline_words) / len(title_words) * 20
        if title_words else 0
    )

    # 3. Profile/description relevance: 15 points
    profile_text = str(
        profile_data.get("profile_text", "") or ""
    ).casefold()

    description = str(
        get_value(job, "description", "") or ""
    ).casefold()

    profile_words = {
        word for word in re.findall(r"[a-z0-9+#.]+", profile_text)
        if len(word) > 2
    }

    description_words = {
        word for word in re.findall(r"[a-z0-9+#.]+", description)
        if len(word) > 2
    }

    relevance_score = (
        len(profile_words & description_words)
        / len(description_words) * 15
        if description_words else 0
    )

    # 4. Experience: 15 points
    minimum_experience = get_value(job, "experience_min_years")
    maximum_experience = get_value(job, "experience_max_years")

    candidate_experience = float(
        profile_data.get("experience_years", 0) or 0
    )

    if minimum_experience is None and maximum_experience is None:
        experience_score = 15

    elif (
        minimum_experience is not None
        and candidate_experience < minimum_experience
    ):
        experience_score = (
            15 * candidate_experience / minimum_experience
            if minimum_experience > 0 else 15
        )

    elif (
        maximum_experience is not None
        and candidate_experience > maximum_experience
    ):
        experience_score = 10

    else:
        experience_score = 15

    score = round(min(
        100,
        skill_score + title_score + relevance_score + experience_score,
    ))

    return {
        "match_score": score,
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
    }


def infer_country(location, existing_country=""):
    """
    Infer country from a job location.
    Returns a normalized country value for filtering.
    """

    existing_country = (existing_country or "").strip().lower()

    valid_countries = {
        "india", "usa", "uk", "canada", "australia",
        "remote", "other"
    }

    if existing_country in valid_countries:
        return existing_country

    location = (location or "").strip().lower()

    if not location:
        return "other"

    # Remote jobs
    if "remote" in location or "work from home" in location:
        return "remote"

    # Country detection
    country_keywords = {
        "india": ["india", "hyderabad", "bangalore", "bengaluru",
                  "mumbai", "pune", "chennai", "delhi", "gurgaon",
                  "noida", "kolkata", "ahmedabad"],
        "usa": ["usa", "united states", "u.s.", "america"],
        "uk": ["uk", "united kingdom", "england", "london",
               "manchester", "scotland"],
        "canada": ["canada", "toronto", "vancouver", "montreal"],
        "australia": ["australia", "sydney", "melbourne", "brisbane"]
    }

    for country, keywords in country_keywords.items():
        if any(keyword in location for keyword in keywords):
            return country

    return "other"

def job_list(request):

    query = request.GET.get("q", "").strip()

    source_filter = request.GET.get(
        "source", "all"
    ).strip().lower()

    country_filter = request.GET.get(
        "country", "all"
    ).strip().lower()

    board_filter = request.GET.get(
        "board", "all"
    ).strip()

    valid_sources = {
        "all",
        "internal",
        "external",
    }

    valid_countries = {
        "all",
        "india",
        "usa",
        "uk",
        "canada",
        "australia",
        "remote",
        "other",
    }

    if source_filter not in valid_sources:
        source_filter = "all"

    if country_filter not in valid_countries:
        country_filter = "all"

    # --------------------------------------------------
    # USER ROLE
    # --------------------------------------------------

    is_professional = (
        request.user.is_authenticated
        and request.user.role == User.Role.PROFESSIONAL
    )

    is_recruiter = (
        request.user.is_authenticated
        and request.user.role == User.Role.RECRUITER
    )

    is_trainer = (
        request.user.is_authenticated
        and request.user.role == User.Role.TRAINER
    )

    show_match_scores = (
        is_professional
        or is_recruiter
        or is_trainer
    )

    # --------------------------------------------------
    # INTERNAL JOBS
    # --------------------------------------------------

    internal_queryset = (
        JobPosting.objects
        .filter(
            status=JobPosting.Status.PUBLISHED,
            company__is_active=True,
            company__subscriptions__status=CompanySubscription.Status.ACTIVE,
            company__subscriptions__starts_at__lte=timezone.now(),
            company__subscriptions__ends_at__gt=timezone.now(),
        )
        .select_related("company")
        .distinct()
    )

    if query:
        internal_queryset = internal_queryset.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(location__icontains=query)
            | Q(skills_required__icontains=query)
            | Q(company__name__icontains=query)
        )

    combined_jobs = []

    for job in internal_queryset:

        location = job.location or "Location not specified"

        country = infer_country(location)

        combined_jobs.append({
            "id": f"internal-{job.pk}",
            "internal_id": job.pk,

            "is_external": False,
            "is_saved": False,

            "title": job.title,
            "company_name": job.company.name,
            "company_slug": job.company.slug,

            "location": location,
            "country": country,

            "description": job.description or "",

            "skills_required": job.skills_required or "",

            "experience_min_years": job.experience_min_years,
            "experience_max_years": job.experience_max_years,

            "employment_type": job.get_employment_type_display(),
            "work_mode": job.get_work_mode_display(),

            "published_at": job.published_at or job.created_at,

            "detail_url": reverse(
                "core:job_detail",
                kwargs={"slug": job.slug},
            ),

            "company_url": reverse(
                "core:company_detail",
                kwargs={"slug": job.company.slug},
            ),

            "apply_url": "",
            "source": "RBiteZone",
        })

    # --------------------------------------------------
    # EXTERNAL JOBS
    # --------------------------------------------------

    external_jobs = get_external_jobs()

    available_sources = sorted({
        str(job.get("source")).strip()
        for job in external_jobs
        if job.get("source")
    })

    for job in external_jobs:

        title = str(
            job.get("title") or ""
        ).strip()

        company_name = str(
            job.get("company_name") or "Employer"
        ).strip()

        location = str(
            job.get("location") or "Location not specified"
        ).strip()

        description = str(
            job.get("description") or ""
        )

        apply_url = str(
            job.get("apply_url") or ""
        ).strip()

        source_name = str(
            job.get("source") or "External job board"
        ).strip()

        if not title or not apply_url.startswith("https://"):
            continue

        searchable_text = " ".join([
            title,
            company_name,
            location,
            description,
            source_name,
        ])

        if (
            query
            and query.casefold() not in searchable_text.casefold()
        ):
            continue

        external_country = infer_country(
            location,
            job.get("country", ""),
        )

        combined_jobs.append({
            **job,

            "id": job.get("id") or f"external-{apply_url}",

            "internal_id": None,
            "is_external": True,
            "is_saved": False,

            "title": title,
            "company_name": company_name,

            "location": location,
            "country": external_country,

            "description": description,

            "skills_required": (
                job.get("skills_required")
                or job.get("required_skills")
                or job.get("skills")
                or ""
            ),

            "experience_min_years": job.get(
                "experience_min_years"
            ),

            "experience_max_years": job.get(
                "experience_max_years"
            ),

            "employment_type": (
                job.get("employment_type")
                or "External listing"
            ),

            "work_mode": job.get("work_mode") or "",

            "published_at": (
                job.get("published_at") or ""
            ),

            "detail_url": apply_url,
            "company_url": None,
            "apply_url": apply_url,

            "source": source_name,
        })

    # --------------------------------------------------
    # FILTER INTERNAL / EXTERNAL
    # --------------------------------------------------

    if source_filter == "internal":

        combined_jobs = [
            job for job in combined_jobs
            if not job["is_external"]
        ]

    elif source_filter == "external":

        combined_jobs = [
            job for job in combined_jobs
            if job["is_external"]
        ]

    # --------------------------------------------------
    # FILTER EXTERNAL JOB BOARD
    # --------------------------------------------------

    if board_filter and board_filter.casefold() != "all":

        combined_jobs = [
            job for job in combined_jobs
            if (
                job["is_external"]
                and job["source"].casefold()
                == board_filter.casefold()
            )
        ]

    else:
        board_filter = "all"

    # --------------------------------------------------
    # COUNTRY AND REMOTE FILTER
    # --------------------------------------------------

    if country_filter == "remote":

        combined_jobs = [
            job for job in combined_jobs
            if (
                "remote" in str(
                    job.get("work_mode", "")
                ).casefold()
                or "remote" in str(
                    job.get("location", "")
                ).casefold()
            )
        ]

    elif country_filter != "all":

        combined_jobs = [
            job for job in combined_jobs
            if str(
                job.get("country", "")
            ).casefold() == country_filter
        ]

    # --------------------------------------------------
    # PERSONALIZED JOB MATCHING
    # PROFESSIONAL / RECRUITER / TRAINER
    # --------------------------------------------------

    if show_match_scores:

        profile_data = extract_profile_data(request.user)

        for job in combined_jobs:

            match_data = calculate_job_match(
                profile_data,
                job,
            )

            job.update(match_data)

    # --------------------------------------------------
    # SAVED JOB STATUS
    # Supports internal jobs and external-job snapshots.
    # External fields must exist on SavedJob for external
    # save/unsave to work (see note below the function).
    # --------------------------------------------------

    if request.user.is_authenticated:

        saved_jobs_qs = SavedJob.objects.filter(user=request.user)

        # Internal RBiteZone jobs
        saved_job_ids = set(
            saved_jobs_qs.exclude(job__isnull=True)
            .values_list("job_id", flat=True)
        )

        for job in combined_jobs:
            if not job["is_external"]:
                job["is_saved"] = job["internal_id"] in saved_job_ids

        # External jobs are matched by source + stable external ID.
        # Check model metadata first so this view remains compatible
        # with the original SavedJob model during migration.
        saved_job_field_names = {
            field.name for field in SavedJob._meta.get_fields()
        }

        required_external_fields = {
            "external_job_id",
            "external_source",
        }

        if required_external_fields.issubset(saved_job_field_names):

            saved_external_rows = saved_jobs_qs.filter(
                external_job_id__gt="",
            ).values_list(
                "external_source",
                "external_job_id",
            )

            saved_external_keys = {
                (
                    str(source or "").strip().casefold(),
                    str(external_id or "").strip(),
                )
                for source, external_id in saved_external_rows
            }

            for job in combined_jobs:
                if job["is_external"]:
                    external_id = str(job.get("id") or "").strip()
                    external_source = str(
                        job.get("source") or ""
                    ).strip().casefold()

                    job["is_saved"] = (
                        bool(external_id)
                        and (
                            external_source,
                            external_id,
                        ) in saved_external_keys
                    )

    # --------------------------------------------------
    # SORT BY PUBLICATION DATE
    # --------------------------------------------------

    def sort_key(job):

        value = job.get("published_at")

        if hasattr(value, "timestamp"):

            try:
                return value.timestamp()

            except (ValueError, OSError):
                return 0

        if isinstance(value, (int, float)):
            return float(value)

        try:
            from datetime import datetime

            parsed = datetime.fromisoformat(
                str(value).replace("Z", "+00:00")
            )

            return parsed.timestamp()

        except (
            ValueError,
            TypeError,
            OSError,
            OverflowError,
        ):
            return 0

    combined_jobs.sort(
        key=sort_key,
        reverse=True,
    )

    # --------------------------------------------------
    # PAGINATION
    # --------------------------------------------------

    paginator = Paginator(
        combined_jobs,
        20,
    )

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    # --------------------------------------------------
    # RESPONSE
    # --------------------------------------------------

    return render(
        request,
        "core/jobs/list.html",
        {
            "page_obj": page_obj,

            "query": query,

            "source_filter": source_filter,
            "country_filter": country_filter,
            "board_filter": board_filter,

            "available_sources": available_sources,

            "is_professional": is_professional,
            "is_recruiter": is_recruiter,
            "is_trainer": is_trainer,

            "show_match_scores": show_match_scores,
        },
    )
    
def job_detail(request, slug):
    job = get_object_or_404(
        JobPosting.objects.select_related("company", "posted_by"),
        slug=slug,
        status=JobPosting.Status.PUBLISHED,
        company__is_active=True,
        company__subscriptions__status=CompanySubscription.Status.ACTIVE,
        company__subscriptions__starts_at__lte=timezone.now(),
        company__subscriptions__ends_at__gt=timezone.now(),
    )
    already_applied = False
    if request.user.is_authenticated:
        already_applied = JobApplication.objects.filter(
            job=job,
            applicant=request.user,
        ).exists()

    return render(
        request,
        "core/jobs/detail.html",
        {"job": job, "already_applied": already_applied},
    )


@login_required
def company_job_list(request, slug):
    company = get_object_or_404(Company, slug=slug, is_active=True)
    if not can_manage_jobs(request.user, company):
        return HttpResponseForbidden("You cannot manage this company's jobs.")

    jobs = company.jobs.select_related("posted_by").order_by("-created_at")
    return render(
        request,
        "core/jobs/company_jobs.html",
        {
            "company": company,
            "jobs": jobs,
            "slot_allowance": job_slot_allowance(company),
            "active_job_count": active_job_count(company),
            "available_slots": available_job_slots(company),
            "subscription": current_subscription(company),
        },
    )



@login_required
def job_create(request, slug):
    company = get_object_or_404(
        Company,
        slug=slug,
        is_active=True,
    )

    if not can_manage_jobs(request.user, company):
        return HttpResponseForbidden(
            "You cannot create jobs for this company."
        )

    # Enforce the plan's active-job slot limit before showing
    # the create form or processing a submitted form.
    if available_job_slots(company) < 1:
        messages.warning(
            request,
            "You've reached your active job limit. "
            "Upgrade your plan to create and publish more jobs."
        )
        return redirect(
            "core:subscription_plans",
            slug=company.slug,
        )

    if request.method == "POST":
        form = JobPostingForm(request.POST)

        if form.is_valid():
            # Check again before saving in case availability changed.
            if available_job_slots(company) < 1:
                messages.warning(
                    request,
                    "You've reached your active job limit. "
                    "Please upgrade your plan to continue."
                )
                return redirect(
                    "core:subscription_plans",
                    slug=company.slug,
                )

            job = form.save(commit=False)
            job.company = company
            job.posted_by = request.user
            job.slug = (
                slugify(job.title)[:200]
                or f"job-{uuid.uuid4().hex[:8]}"
            )
            job.status = JobPosting.Status.DRAFT

            # Keep job slugs unique.
            base_slug = job.slug
            counter = 2

            while JobPosting.objects.filter(
                slug=job.slug
            ).exists():
                job.slug = f"{base_slug}-{counter}"
                counter += 1

            job.save()

            messages.success(
                request,
                "Draft saved successfully. "
                "Publish it when you're ready."
            )

            return redirect(
                "core:company_jobs",
                slug=company.slug,
            )
    else:
        form = JobPostingForm()

    return render(
        request,
        "core/jobs/job_form.html",
        {
            "company": company,
            "form": form,
            "page_title": "Create job",
            "slot_allowance": job_slot_allowance(company),
            "active_job_count": active_job_count(company),
            "available_slots": available_job_slots(company),
            "subscription": current_subscription(company),
        },
    )


@login_required
def job_edit(request, slug, job_id):
    company = get_object_or_404(Company, slug=slug, is_active=True)
    if not can_manage_jobs(request.user, company):
        return HttpResponseForbidden("You cannot edit this company's jobs.")

    job = get_object_or_404(JobPosting, pk=job_id, company=company)

    if request.method == "POST":
        form = JobPostingForm(request.POST, instance=job)
        if form.is_valid():
            form.save()
            messages.success(request, "Job updated.")
            return redirect("core:company_jobs", slug=company.slug)
    else:
        form = JobPostingForm(instance=job)

    return render(
        request,
        "core/jobs/job_form.html",
        {
            "company": company,
            "form": form,
            "job": job,
            "page_title": "Edit job",
        },
    )


@login_required
@require_POST
@transaction.atomic
def job_publish(request, slug, job_id):
    company = get_object_or_404(
        Company.objects.select_for_update(),
        slug=slug,
        is_active=True,
    )
    if not can_manage_jobs(request.user, company):
        return HttpResponseForbidden("You cannot publish jobs for this company.")

    job = get_object_or_404(
        JobPosting.objects.select_for_update(),
        pk=job_id,
        company=company,
    )

    if job.status == JobPosting.Status.PUBLISHED:
        messages.info(request, "This job is already published.")
        return redirect("core:company_jobs", slug=slug)

    if not current_subscription(company):
        messages.error(
            request,
            "Your company needs an active subscription to publish jobs.",
        )
        return redirect("core:subscription_plans", slug=slug)

    if available_job_slots(company) < 1:
        messages.error(
            request,
            "Your company has no available job slots. Upgrade your plan or purchase more slots.",
        )
        return redirect("core:subscription_plans", slug=slug)

    job.status = JobPosting.Status.PUBLISHED
    job.published_at = timezone.now()
    job.save(update_fields=["status", "published_at", "updated_at"])

    messages.success(request, "Job published successfully.")
    return redirect("core:company_jobs", slug=slug)


@login_required
@require_POST
def job_close(request, slug, job_id):
    company = get_object_or_404(Company, slug=slug, is_active=True)
    if not can_manage_jobs(request.user, company):
        return HttpResponseForbidden("You cannot close jobs for this company.")

    job = get_object_or_404(JobPosting, pk=job_id, company=company)
    if job.status == JobPosting.Status.PUBLISHED:
        job.status = JobPosting.Status.CLOSED
        job.save(update_fields=["status", "updated_at"])
        messages.success(request, "Job closed. Its active slot is now available.")

    return redirect("core:company_jobs", slug=slug)


@login_required
def job_apply(request, slug):
    job = get_object_or_404(
        JobPosting.objects.select_related("company"),
        slug=slug,
        status=JobPosting.Status.PUBLISHED,
        company__is_active=True,
        company__subscriptions__status=CompanySubscription.Status.ACTIVE,
        company__subscriptions__starts_at__lte=timezone.now(),
        company__subscriptions__ends_at__gt=timezone.now(),
    )

    if request.user.role not in (
        User.Role.PROFESSIONAL,
        User.Role.RECRUITER,
    ):
        messages.error(
            request,
            "This account type cannot apply for jobs. Sign in with a professional or recruiter account.",
        )
        return redirect("core:job_detail", slug=job.slug)

    if job.application_deadline and job.application_deadline < timezone.localdate():
        messages.error(request, "The application deadline has passed.")
        return redirect("core:job_detail", slug=job.slug)

    if job.company.memberships.filter(
        user=request.user,
        is_active=True,
    ).exists():
        messages.error(
            request,
            "You cannot apply for a job posted by a company you currently belong to.",
        )
        return redirect("core:job_detail", slug=job.slug)

    if JobApplication.objects.filter(job=job, applicant=request.user).exists():
        messages.info(request, "You have already applied for this job.")
        return redirect("core:my_applications")

    if request.method == "POST":
        form = JobApplicationForm(request.POST, request.FILES)
        if form.is_valid():
            application = form.save(commit=False)
            application.job = job
            application.applicant = request.user
            application.save()
            messages.success(request, "Your application has been submitted.")
            return redirect("core:my_applications")
    else:
        form = JobApplicationForm()

    return render(
        request,
        "core/jobs/apply.html",
        {"job": job, "form": form},
    )


@login_required
def my_applications(request):
    applications = (
        JobApplication.objects.filter(applicant=request.user)
        .select_related("job", "job__company")
        .order_by("-applied_at")
    )
    return render(
        request,
        "core/jobs/my_applications.html",
        {"applications": applications},
    )


@login_required
def company_applications(request, slug):
    from .services import (
        extract_profile_data,
        calculate_job_match,
    )

    company = get_object_or_404(
        Company,
        slug=slug,
        is_active=True,
    )

    # Only authorized company members can access applicants.
    if not can_manage_jobs(request.user, company):
        return HttpResponseForbidden(
            "You cannot view this company's applications."
        )

    applications = list(
        JobApplication.objects.filter(
            job__company=company
        )
        .select_related(
            "job",
            "applicant",
            "applicant__professional_profile",
        )
        .prefetch_related(
            "applicant__professional_profile__profile_skills__skill",
            "applicant__professional_profile__experiences",
        )
        .order_by("-applied_at")
    )

    # --------------------------------------------------
    # CALCULATE CANDIDATE-TO-JOB MATCH SCORES
    # --------------------------------------------------

    for application in applications:

        applicant = application.applicant
        job = application.job

        try:
            profile_data = extract_profile_data(applicant)

            match_data = calculate_job_match(
                profile_data,
                job,
            )

            application.match_score = match_data["match_score"]

            application.matched_skills = (
                match_data["matched_skills"]
            )

            application.missing_skills = (
                match_data["missing_skills"]
            )

            application.match_level = (
                "Excellent" if application.match_score >= 85
                else "Strong" if application.match_score >= 70
                else "Moderate" if application.match_score >= 50
                else "Low"
            )

        except Exception:
            application.match_score = None
            application.matched_skills = []
            application.missing_skills = []
            application.match_level = "Unavailable"

    # Highest matching candidates first.
    applications.sort(
        key=lambda item: (
            item.match_score is not None,
            item.match_score if item.match_score is not None else -1,
            item.applied_at,
        ),
        reverse=True,
    )

    return render(
        request,
        "core/jobs/company_applications.html",
        {
            "company": company,
            "applications": applications,
            "application_status_choices": JobApplication.Status.choices,
        },
    )
    
@login_required
@require_POST
def application_update_status(request, slug, application_id):
    company = get_object_or_404(Company, slug=slug, is_active=True)
    if not can_manage_jobs(request.user, company):
        return HttpResponseForbidden("You cannot manage this company's applications.")

    application = get_object_or_404(
        JobApplication,
        pk=application_id,
        job__company=company,
    )
    allowed_statuses = {
        choice[0] for choice in JobApplication.Status.choices
        if choice[0] != JobApplication.Status.WITHDRAWN
    }
    new_status = request.POST.get("status", "")
    if new_status not in allowed_statuses:
        messages.error(request, "Invalid application status.")
    else:
        application.status = new_status
        application.save(update_fields=["status", "updated_at"])
        messages.success(request, "Application status updated.")

    return redirect("core:company_applications", slug=slug)

from decimal import Decimal
import razorpay



@login_required
def subscription_plans(request, slug):
    company = get_object_or_404(
        Company,
        slug=slug,
        is_active=True,
    )

    if not can_manage_billing(request.user, company):
        return HttpResponseForbidden(
            "You cannot manage this company's billing."
        )

    # The active subscription is the authoritative current plan.
    subscription = current_subscription(company)

    # Keep the latest record visible if a subscription expired or was cancelled.
    latest_subscription = (
        CompanySubscription.objects
        .filter(company=company)
        .select_related("plan")
        .order_by("-created_at")
        .first()
    )

    plans = JobPlan.objects.filter(
        is_active=True
    ).order_by("price", "name")

    allowance = job_slot_allowance(company)
    active_jobs = active_job_count(company)

    return render(
        request,
        "core/billing/plans.html",
        {
            "company": company,
            "plans": plans,
            "subscription": subscription,
            "latest_subscription": latest_subscription,
            "allowance": allowance,
            "active_jobs": active_jobs,
            "available_slots": max(0, allowance - active_jobs),
        },
    )


@login_required
@require_POST
def subscription_checkout(request, slug, plan_id):
    company = get_object_or_404(
        Company,
        slug=slug,
        is_active=True,
    )

    if not can_manage_billing(request.user, company):
        return HttpResponseForbidden(
            "You cannot manage this company's billing."
        )

    plan = get_object_or_404(
        JobPlan,
        pk=plan_id,
        is_active=True,
    )

    subscription = current_subscription(company)

    if subscription and subscription.plan_id == plan.pk:
        messages.info(
            request,
            f"{plan.name} is already your current plan.",
        )
        return redirect("core:subscription_plans", slug=slug)

    active_jobs = active_job_count(company)

    if plan.active_job_slots < active_jobs:
        messages.error(
            request,
            (
                f"The {plan.name} plan allows {plan.active_job_slots} "
                f"active jobs, but your company currently has {active_jobs}. "
                "Close enough published jobs before switching plans."
            ),
        )
        return redirect("core:subscription_plans", slug=slug)

    if plan.is_free or plan.price <= 0:
        now = timezone.now()

        with transaction.atomic():
            CompanySubscription.objects.filter(
                company=company,
                status=CompanySubscription.Status.ACTIVE,
            ).update(
                status=CompanySubscription.Status.CANCELLED,
            )

            CompanySubscription.objects.create(
                company=company,
                plan=plan,
                status=CompanySubscription.Status.ACTIVE,
                starts_at=now,
                ends_at=now + timedelta(
                    days=plan.billing_period_days
                ),
            )

        messages.success(
            request,
            f"{plan.name} plan is now your current plan.",
        )
        return redirect("core:subscription_plans", slug=slug)

    if (
        not settings.RAZORPAY_KEY_ID
        or not settings.RAZORPAY_KEY_SECRET
    ):
        messages.error(
            request,
            "Online payments are not configured. Please contact support.",
        )
        return redirect("core:subscription_plans", slug=slug)

    try:
        client = razorpay.Client(
            auth=(
                settings.RAZORPAY_KEY_ID,
                settings.RAZORPAY_KEY_SECRET,
            )
        )

        amount_paise = int(plan.price * Decimal("100"))

        order = client.order.create({
            "amount": amount_paise,
            "currency": plan.currency,
            "receipt": f"rbz-{uuid.uuid4().hex[:20]}",
            "notes": {
                "company_id": str(company.pk),
                "plan_id": str(plan.pk),
                "initiated_by": str(request.user.pk),
            },
        })

        PaymentTransaction.objects.create(
            company=company,
            plan=plan,
            initiated_by=request.user,
            amount=plan.price,
            currency=plan.currency,
            provider="RAZORPAY",
            provider_order_id=order["id"],
            status=PaymentTransaction.Status.CREATED,
        )

    except Exception:
        import logging

        logging.getLogger(__name__).exception(
            "Could not create Razorpay order for company %s",
            company.pk,
        )

        messages.error(
            request,
            "Checkout could not be started. Please try again.",
        )
        return redirect("core:subscription_plans", slug=slug)

    return render(
        request,
        "core/billing/checkout.html",
        {
            "company": company,
            "plan": plan,
            "razorpay_order_id": order["id"],
            "razorpay_key_id": settings.RAZORPAY_KEY_ID,
            "amount_paise": amount_paise,
            "currency": plan.currency,
            "user": request.user,
        },
    )




import logging

import razorpay

from decimal import Decimal
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError, transaction
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)


@login_required
@require_POST
def subscription_verify_payment(request, slug):
    company = get_object_or_404(
        Company,
        slug=slug,
        is_active=True,
    )

    if not can_manage_billing(request.user, company):
        return HttpResponseForbidden(
            "You cannot manage this company's billing."
        )

    order_id = request.POST.get("razorpay_order_id", "").strip()
    payment_id = request.POST.get("razorpay_payment_id", "").strip()
    signature = request.POST.get("razorpay_signature", "").strip()

    plans_url = "core:subscription_plans"

    if not order_id or not payment_id or not signature:
        messages.error(
            request,
            "Payment verification details are missing.",
        )
        return redirect(plans_url, slug=slug)

    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        messages.error(
            request,
            "Online payments are not configured.",
        )
        return redirect(plans_url, slug=slug)

    # Find the transaction without holding a database transaction open.
    payment = get_object_or_404(
        PaymentTransaction.objects.select_related("plan"),
        company=company,
        initiated_by=request.user,
        provider_order_id=order_id,
        provider="RAZORPAY",
    )

    if payment.status == PaymentTransaction.Status.REFUNDED:
        messages.info(
            request,
            "This payment has already been refunded.",
        )
        return redirect(plans_url, slug=slug)

    if payment.status == PaymentTransaction.Status.PAID:
        # Do not create a second subscription for an already processed payment.
        already_active = CompanySubscription.objects.filter(
            company=company,
            plan=payment.plan,
            status=CompanySubscription.Status.ACTIVE,
            starts_at__lte=timezone.now(),
            ends_at__gt=timezone.now(),
        ).exists()

        if already_active:
            messages.info(
                request,
                "This payment has already been processed.",
            )
        else:
            messages.warning(
                request,
                "This payment is recorded as paid, but subscription "
                "activation needs reconciliation. Please contact support."
            )

        return redirect(plans_url, slug=slug)

    if payment.status not in (
        PaymentTransaction.Status.CREATED,
        PaymentTransaction.Status.PENDING,
    ):
        messages.error(
            request,
            "This payment cannot be processed. Please contact support."
        )
        return redirect(plans_url, slug=slug)

    client = razorpay.Client(
        auth=(
            settings.RAZORPAY_KEY_ID,
            settings.RAZORPAY_KEY_SECRET,
        )
    )

    # Verify the signature before trusting the payment ID submitted by
    # the browser. Do not change the payment status on a network error.
    try:
        client.utility.verify_payment_signature({
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": signature,
        })
    except Exception:
        logger.exception(
            "Razorpay signature verification failed for order %s",
            order_id,
        )
        messages.error(
            request,
            "We couldn't verify the payment signature. "
            "If money was deducted, contact support before retrying."
        )
        return redirect(plans_url, slug=slug)

    # Fetch the provider's payment state OUTSIDE transaction.atomic().
    try:
        provider_payment = client.payment.fetch(payment_id)

        expected_paise = int(payment.amount * Decimal("100"))

        if provider_payment.get("order_id") != order_id:
            raise ValueError("Payment order does not match.")

        if provider_payment.get("status") != "captured":
            messages.warning(
                request,
                "Your payment is not captured yet. "
                "Please wait for confirmation before retrying."
            )
            return redirect(plans_url, slug=slug)

        if int(provider_payment.get("amount", 0)) != expected_paise:
            raise ValueError("Payment amount does not match.")

        if provider_payment.get("currency") != payment.currency:
            raise ValueError("Payment currency does not match.")

    except Exception:
        logger.exception(
            "Unable to confirm captured payment for order %s",
            order_id,
        )
        messages.error(
            request,
            "We couldn't confirm the final payment status. "
            "No new subscription was activated. Please contact support "
            "if money was deducted; the payment will need reconciliation."
        )
        return redirect(plans_url, slug=slug)

    # This helper requests a refund only after signature verification and
    # confirmation that Razorpay reports the payment as captured.
    def refund_captured_payment(reason):
        try:
            # Reuse an existing refund rather than creating another one.
            existing = PaymentTransaction.objects.filter(
                pk=payment.pk
            ).first()

            if existing and existing.refund_id:
                messages.warning(
                    request,
                    "Your subscription could not be activated. "
                    "A refund request already exists; its status is "
                    f"{existing.refund_status or 'being checked'}.",
                )
                return

            refund_response = client.payment.refund(
                payment_id,
                {
                    "amount": expected_paise,
                    "speed": "normal",
                    "receipt": f"rbz-refund-{payment.pk}",
                    "notes": {
                        "reason": reason[:200],
                        "company_id": str(company.pk),
                        "payment_transaction_id": str(payment.pk),
                    },
                },
            )

            refund_id = refund_response.get("id", "")
            refund_status = refund_response.get("status", "pending")

            # Save refund tracking after the refund API call.
            updates = {
                "refund_id": refund_id,
                "refund_status": refund_status,
                "refund_error": "",
            }

            if refund_status == "processed":
                updates["status"] = PaymentTransaction.Status.REFUNDED

            PaymentTransaction.objects.filter(pk=payment.pk).update(
                **updates
            )

            if refund_status == "processed":
                messages.warning(
                    request,
                    "Your subscription could not be activated. "
                    "Razorpay has processed your refund."
                )
            else:
                messages.warning(
                    request,
                    "Your subscription could not be activated. "
                    f"Refund status: {refund_status}. "
                    "Please check the payment status again later."
                )

            logger.warning(
                "Refund requested for payment transaction %s: %s (%s)",
                payment.pk,
                refund_id,
                reason,
            )

        except Exception as exc:
            logger.exception(
                "Refund request failed for payment transaction %s",
                payment.pk,
            )

            # Best-effort persistence. If SQLite is still locked, the
            # exception is logged and must be reconciled from Razorpay.
            try:
                PaymentTransaction.objects.filter(pk=payment.pk).update(
                    refund_status="failed",
                    refund_error=str(exc)[:2000],
                )
            except Exception:
                logger.exception(
                    "Could not persist refund failure for transaction %s",
                    payment.pk,
                )

            messages.error(
                request,
                "Your payment was captured, but subscription activation "
                "failed and the refund request could not be confirmed. "
                "Please contact support. Do not pay again."
            )

    # Check capacity before activation. A plan that cannot support the
    # company's currently published jobs must not be activated.
    active_jobs = active_job_count(company)

    if payment.plan.active_job_slots < active_jobs:
        refund_captured_payment(
            "Selected plan has fewer job slots than current active jobs."
        )
        return redirect(plans_url, slug=slug)

    now = timezone.now()

    try:
        # Keep the database transaction short: no Razorpay API calls here.
        with transaction.atomic():
            locked_payment = (
                PaymentTransaction.objects
                .select_for_update()
                .select_related("plan")
                .get(pk=payment.pk)
            )

            if locked_payment.status == PaymentTransaction.Status.PAID:
                messages.info(
                    request,
                    "This payment has already been processed."
                )
                return redirect(plans_url, slug=slug)

            if locked_payment.status not in (
                PaymentTransaction.Status.CREATED,
                PaymentTransaction.Status.PENDING,
            ):
                messages.error(
                    request,
                    "This payment is no longer eligible for activation."
                )
                return redirect(plans_url, slug=slug)

            # Protect against the same provider payment being used twice.
            duplicate_payment = PaymentTransaction.objects.filter(
                provider="RAZORPAY",
                provider_payment_id=payment_id,
                status__in=[
                    PaymentTransaction.Status.PAID,
                    PaymentTransaction.Status.REFUNDED,
                ],
            ).exclude(pk=locked_payment.pk).exists()

            if duplicate_payment:
                raise ValueError(
                    "This Razorpay payment is already linked to another "
                    "transaction."
                )

            # Recheck slot usage before activating.
            if active_job_count(company) > locked_payment.plan.active_job_slots:
                raise ValueError(
                    "The company's active job count changed during checkout."
                )

            locked_payment.provider_payment_id = payment_id
            locked_payment.provider_signature = signature
            locked_payment.status = PaymentTransaction.Status.PAID
            locked_payment.paid_at = now
            locked_payment.save(update_fields=[
                "provider_payment_id",
                "provider_signature",
                "status",
                "paid_at",
            ])

            current_subscription_record = (
                CompanySubscription.objects.select_for_update()
                .filter(
                    company=company,
                    status=CompanySubscription.Status.ACTIVE,
                    starts_at__lte=now,
                    ends_at__gt=now,
                )
                .order_by("-ends_at")
                .first()
            )

            if (
                current_subscription_record
                and current_subscription_record.plan_id == locked_payment.plan_id
            ):
                current_subscription_record.ends_at += timedelta(
                    days=locked_payment.plan.billing_period_days
                )
                current_subscription_record.save(update_fields=["ends_at", "updated_at"])
            else:
                if current_subscription_record:
                    current_subscription_record.status = CompanySubscription.Status.CANCELLED
                    current_subscription_record.save(update_fields=["status", "updated_at"])

                CompanySubscription.objects.create(
                    company=company,
                    plan=locked_payment.plan,
                    status=CompanySubscription.Status.ACTIVE,
                    starts_at=now,
                    ends_at=now + timedelta(days=locked_payment.plan.billing_period_days),
                )

    except Exception as exc:
        logger.exception(
            "Subscription activation failed for payment transaction %s",
            payment.pk,
        )

        # The atomic block has exited and rolled back before this call.
        # Attempt a refund for the confirmed captured payment.
        refund_captured_payment(
            f"Subscription activation failed: {type(exc).__name__}"
        )
        return redirect(plans_url, slug=slug)

    messages.success(
        request,
        f"{payment.plan.name} is now your current plan.",
    )
    return redirect(plans_url, slug=slug)


@login_required
def application_resume_download(request, slug, application_id):
    company = get_object_or_404(Company, slug=slug, is_active=True)

    if not can_manage_jobs(request.user, company):
        return HttpResponseForbidden("You cannot access these applications.")

    application = get_object_or_404(
        JobApplication.objects.select_related("job"),
        pk=application_id,
        job__company=company,
    )

    if not application.resume:
        messages.error(request, "No resume is attached to this application.")
        return redirect("core:company_applications", slug=slug)

    response = FileResponse(
        application.resume.open("rb"),
        as_attachment=True,
        filename=application.resume.name.rsplit("/", 1)[-1],
    )
    return response

from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_GET

from .models import (
    ConnectionRequest,
    UserFollow,
    CompanyFollow,
    FeedPost,
    FeedLike,
    FeedComment,
    FeedNotification,
)


# =========================================================
# NETWORK AND SOCIAL FEED VIEWS
# Keep this section only once in core/views.py
# =========================================================

from django.utils.http import url_has_allowed_host_and_scheme


def _social_redirect(request, fallback="core:dashboard", **kwargs):
    """Redirect to a safe local next URL or a named fallback."""
    next_url = request.POST.get("next", "").strip()

    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)

    return redirect(fallback, **kwargs)


def _notify(
    recipient,
    actor,
    notification_type,
    message,
    post=None,
    connection_request=None,
):
    if not recipient or recipient.pk == actor.pk:
        return

    FeedNotification.objects.create(
        recipient=recipient,
        actor=actor,
        notification_type=notification_type,
        message=message[:250],
        post=post,
        connection_request=connection_request,
    )


def _feed_posts_for_user(user):
    """Return posts with the current user's like state annotated."""
    return (
        FeedPost.objects
        .annotate(
            liked_by_me=Exists(
                FeedLike.objects.filter(
                    post_id=OuterRef("pk"),
                    user=user,
                )
            )
        )
        .select_related(
            "author",
            "company",
            "shared_post",
            "shared_post__author",
            "shared_post__company",
        )
        .prefetch_related(
            "likes",
            "comments__user",
        )
        .order_by("-created_at")
    )


# =========================================================
# NETWORK HOME
# =========================================================

@login_required
def network_home(request):
    """Show requests, deduplicated connections, and people not yet connected."""
    user = request.user
    admin_filter = ~Q(is_superuser=True) & ~Q(role=User.Role.SUPERUSER)

    incoming = (
        ConnectionRequest.objects.filter(
            recipient=user,
            status=ConnectionRequest.Status.PENDING,
        )
        .filter(sender__is_superuser=False)
        .exclude(sender__role=User.Role.SUPERUSER)
        .select_related("sender", "sender__professional_profile")
        .order_by("-created_at")
    )
    outgoing = (
        ConnectionRequest.objects.filter(
            sender=user,
            status=ConnectionRequest.Status.PENDING,
        )
        .filter(recipient__is_superuser=False)
        .exclude(recipient__role=User.Role.SUPERUSER)
        .select_related("recipient", "recipient__professional_profile")
        .order_by("-created_at")
    )

    accepted = (
        ConnectionRequest.objects.filter(
            Q(sender=user) | Q(recipient=user),
            status=ConnectionRequest.Status.ACCEPTED,
        )
        .select_related(
            "sender", "recipient",
            "sender__professional_profile", "recipient__professional_profile",
        )
        .order_by("-updated_at", "-created_at")
    )
    # Keep the legacy `connections` context (ConnectionRequest objects) while
    # removing duplicate people caused by historical reverse-direction rows.
    connections = []
    connection_people = []
    connected_ids = set()
    for relation in accepted:
        person = relation.recipient if relation.sender_id == user.pk else relation.sender
        if person.pk == user.pk or person.pk in connected_ids:
            continue
        if person.is_superuser or person.role == User.Role.SUPERUSER:
            continue
        connected_ids.add(person.pk)
        connections.append(relation)
        connection_people.append(person)

    related_ids = set(
        ConnectionRequest.objects.filter(Q(sender=user) | Q(recipient=user))
        .exclude(status__in=[
            ConnectionRequest.Status.REJECTED,
            ConnectionRequest.Status.WITHDRAWN,
        ])
        .values_list("sender_id", flat=True)
    ) | set(
        ConnectionRequest.objects.filter(Q(sender=user) | Q(recipient=user))
        .exclude(status__in=[
            ConnectionRequest.Status.REJECTED,
            ConnectionRequest.Status.WITHDRAWN,
        ])
        .values_list("recipient_id", flat=True)
    )
    related_ids.discard(user.pk)

    people = User.objects.filter(is_active=True).filter(admin_filter).exclude(pk=user.pk)
    if not (user.is_superuser or user.role == User.Role.SUPERUSER):
        allowed_visibility = (
            ["PUBLIC", "SIGNED_IN", "RECRUITERS"]
            if user.role == User.Role.RECRUITER
            else ["PUBLIC", "SIGNED_IN"]
        )
        people = people.filter(
            Q(professional_profile__isnull=True)
            | Q(professional_profile__profile_visibility__in=allowed_visibility)
        )

    # Do not recommend users already connected to, or in an active request
    # relationship with, the current user.
    people = people.exclude(pk__in=related_ids)
    query = request.GET.get("q", "").strip()
    if query:
        people = people.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(professional_profile__headline__icontains=query)
        )

    people = list(
        people.select_related("professional_profile")
        .order_by("first_name", "last_name", "username")
        .distinct()[:30]
    )
    network_status_by_user = {person.pk: "connect" for person in people}

    return render(
        request,
        "core/network/home.html",
        {
            "incoming": incoming,
            "outgoing": outgoing,
            "connections": connections,
            "connection_people": connection_people,
            "people": people,
            "query": query,
            "network_status_by_user": network_status_by_user,
            "connected_ids": connected_ids,
        },
    )


# =========================================================
# CONNECTION REQUESTS
# =========================================================

@login_required
@require_POST
def connection_request_send(request, user_id):
    recipient = get_object_or_404(User, pk=user_id, is_active=True)

    if recipient.pk == request.user.pk:
        messages.error(request, "You cannot connect with yourself.")
        return _social_redirect(request, "core:network_home")
    if recipient.is_superuser or recipient.role == User.Role.SUPERUSER:
        messages.error(request, "Platform administrators are not available for connection requests.")
        return _social_redirect(request, "core:network_home")

    # Only Premium users can attach a personalized connection note.
    note = request.POST.get("message", "").strip()[:500] if getattr(request.user, "is_premium", False) else ""

    with transaction.atomic():
        pair_qs = ConnectionRequest.objects.select_for_update().filter(
            Q(sender=request.user, recipient=recipient)
            | Q(sender=recipient, recipient=request.user)
        ).order_by("-updated_at", "-created_at")
        pair = list(pair_qs)
        accepted = next((r for r in pair if r.status == ConnectionRequest.Status.ACCEPTED), None)
        if accepted:
            messages.info(request, "You are already connected.")
            return _social_redirect(request, "core:network_home")

        pending = next((r for r in pair if r.status == ConnectionRequest.Status.PENDING), None)
        if pending:
            if pending.sender_id == request.user.pk:
                messages.info(request, "Your connection request is already pending.")
            else:
                messages.info(request, "This person has already requested to connect. Please review the incoming request.")
            return _social_redirect(request, "core:network_home")

        # Clear terminal historical rows so a fresh request cannot conflict
        # with an old reverse-direction row or the directional unique constraint.
        for old in pair:
            old.delete()
        connection = ConnectionRequest.objects.create(
            sender=request.user,
            recipient=recipient,
            message=note,
        )

    _notify(
        recipient,
        request.user,
        FeedNotification.NotificationType.CONNECTION_REQUEST,
        f"{request.user.get_full_name() or request.user.username} sent you a connection request.",
        connection_request=connection,
    )
    messages.success(request, "Connection request sent.")
    return _social_redirect(request, "core:network_home")


@login_required
@require_POST
def connection_request_review(request, request_id, decision):
    with transaction.atomic():
        connection = get_object_or_404(
            ConnectionRequest.objects.select_for_update(),
            pk=request_id,
            recipient=request.user,
            status=ConnectionRequest.Status.PENDING,
        )
        if decision == "accept":
            # If historical duplicate reverse-direction rows exist, withdraw
            # other pending rows for this same pair before accepting this one.
            ConnectionRequest.objects.filter(
                Q(sender=connection.sender, recipient=connection.recipient)
                | Q(sender=connection.recipient, recipient=connection.sender),
                status=ConnectionRequest.Status.PENDING,
            ).exclude(pk=connection.pk).update(
                status=ConnectionRequest.Status.WITHDRAWN,
                updated_at=timezone.now(),
            )
            connection.status = ConnectionRequest.Status.ACCEPTED
            connection.save(update_fields=["status", "updated_at"])
        elif decision == "reject":
            connection.status = ConnectionRequest.Status.REJECTED
            connection.save(update_fields=["status", "updated_at"])
        else:
            messages.error(request, "Invalid connection action.")
            return _social_redirect(request, "core:network_home")

    if decision == "accept":
        _notify(
            connection.sender,
            request.user,
            FeedNotification.NotificationType.CONNECTION_ACCEPTED,
            f"{request.user.get_full_name() or request.user.username} accepted your connection request.",
            connection_request=connection,
        )
        messages.success(request, "Connection request accepted. You are now connected.")
    else:
        messages.info(request, "Connection request rejected.")
    return _social_redirect(request, "core:network_home")


@login_required
@require_POST
def connection_request_withdraw(request, request_id):
    connection = get_object_or_404(
        ConnectionRequest,
        pk=request_id,
        sender=request.user,
        status=ConnectionRequest.Status.PENDING,
    )
    connection.status = ConnectionRequest.Status.WITHDRAWN
    connection.save(update_fields=["status", "updated_at"])
    messages.success(request, "Connection request withdrawn.")
    return _social_redirect(request, "core:network_home")


# =========================================================
# FOLLOW USERS
# =========================================================

@login_required
@require_POST
def user_follow_toggle(request, user_id):
    target = get_object_or_404(
        User,
        pk=user_id,
        is_active=True,
    )

    if target.pk == request.user.pk:
        messages.error(request, "You cannot follow yourself.")
        return _social_redirect(request, "core:network_home")

    follow, created = UserFollow.objects.get_or_create(
        follower=request.user,
        following=target,
    )

    if created:
        messages.success(request, "You are now following this person.")
    else:
        follow.delete()
        messages.success(request, "You unfollowed this person.")

    return _social_redirect(request, "core:network_home")


# =========================================================
# FEED HOME
# =========================================================

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.utils import timezone
from django.shortcuts import render

from .models import (
    CompanyFollow,
    UserFollow,
    FeedNotification,
    Advertisement,
)


@login_required
def feed_home(request):

    # --------------------------------------------------
    # FEED POSTS
    # --------------------------------------------------

    posts = _feed_posts_for_user(request.user)[:50]

    # --------------------------------------------------
    # FOLLOWED COMPANIES
    # --------------------------------------------------

    followed_company_ids = set(
        CompanyFollow.objects.filter(
            user=request.user,
        ).values_list("company_id", flat=True)
    )

    # --------------------------------------------------
    # FOLLOWED USERS
    # --------------------------------------------------

    followed_user_ids = set(
        UserFollow.objects.filter(
            follower=request.user,
        ).values_list("following_id", flat=True)
    )

    # --------------------------------------------------
    # UNREAD NOTIFICATIONS
    # --------------------------------------------------

    unread_notification_count = FeedNotification.objects.filter(
        recipient=request.user,
        is_read=False,
    ).count()

    # --------------------------------------------------
    # DYNAMIC ADVERTISEMENTS
    # --------------------------------------------------

    now = timezone.now()
    user_role = getattr(request.user, "role", "")

    available_ads = Advertisement.objects.filter(
        is_active=True,
    ).filter(
        Q(starts_at__isnull=True) | Q(starts_at__lte=now),
        Q(ends_at__isnull=True) | Q(ends_at__gt=now),
    ).filter(
        Q(target_audience="") | Q(target_audience=user_role)
    ).order_by("-created_at")

    left_ads = available_ads.filter(
        placement=Advertisement.Placement.LEFT
    )[:3]

    right_ads = available_ads.filter(
        placement=Advertisement.Placement.RIGHT
    )[:3]

    # --------------------------------------------------
    # RENDER FEED
    # --------------------------------------------------

    return render(
        request,
        "core/feed/home.html",
        {
            "posts": posts,
            "followed_company_ids": followed_company_ids,
            "followed_user_ids": followed_user_ids,
            "unread_notification_count": unread_notification_count,

            # Dynamic advertisements
            "left_ads": left_ads,
            "right_ads": right_ads,
        },
    )

# =========================================================
# CREATE POST
# =========================================================

@login_required
@require_POST
def feed_post_create(request):
    content = request.POST.get("content", "").strip()
    image = request.FILES.get("image")
    company_id = request.POST.get("company_id")
    company = None

    if not content and not image:
        messages.error(request, "Add text or an image before publishing.")
        return _social_redirect(request, "core:feed_home")

    if image and image.size > 5 * 1024 * 1024:
        messages.error(request, "Images must be 5 MB or smaller.")
        return _social_redirect(request, "core:feed_home")

    if company_id:
        company = get_object_or_404(
            Company,
            pk=company_id,
            is_active=True,
        )

        membership = active_membership(request.user, company)

        is_platform_admin = (
            request.user.is_superuser
            or request.user.role == User.Role.SUPERUSER
        )

        can_publish = is_platform_admin or bool(
            membership
            and (
                membership.role == CompanyMembership.Role.ADMIN
                or membership.can_edit_company
            )
        )

        if not can_publish:
            return HttpResponseForbidden(
                "You do not have permission to publish for this company."
            )

    FeedPost.objects.create(
        author=request.user,
        company=company,
        content=content[:5000],
        image=image,
    )

    messages.success(request, "Your post has been published.")
    return _social_redirect(request, "core:feed_home")


# =========================================================
# LIKE / UNLIKE POST
# =========================================================

@login_required
@require_POST
def feed_like_toggle(request, post_id):
    post = get_object_or_404(
        FeedPost.objects.select_related("author", "company"),
        pk=post_id,
    )

    like, created = FeedLike.objects.get_or_create(
        post=post,
        user=request.user,
    )

    if created:
        recipient = post.author

        # Company posts notify the company creator, where applicable.
        if (
            post.company_id
            and post.company.created_by_id != request.user.pk
        ):
            recipient = post.company.created_by

        _notify(
            recipient,
            request.user,
            FeedNotification.NotificationType.POST_LIKE,
            (
                f"{request.user.get_full_name() or request.user.username} "
                "liked your post."
            ),
            post=post,
        )
    else:
        like.delete()

    return _social_redirect(request, "core:feed_home")


# =========================================================
# COMMENT ON POST
# =========================================================

@login_required
@require_POST
def feed_comment_create(request, post_id):
    post = get_object_or_404(
        FeedPost.objects.select_related("author", "company"),
        pk=post_id,
    )

    content = request.POST.get("content", "").strip()

    if not content:
        messages.error(request, "Comment cannot be empty.")
        return _social_redirect(request, "core:feed_home")

    comment = FeedComment.objects.create(
        post=post,
        user=request.user,
        content=content[:2000],
    )

    recipient = post.author

    if (
        post.company_id
        and post.company.created_by_id != request.user.pk
    ):
        recipient = post.company.created_by

    _notify(
        recipient,
        request.user,
        FeedNotification.NotificationType.POST_COMMENT,
        (
            f"{request.user.get_full_name() or request.user.username} "
            "commented on your post."
        ),
        post=post,
    )

    return _social_redirect(request, "core:feed_home")


# =========================================================
# SHARE POST
# =========================================================

@login_required
@require_POST
def feed_share(request, post_id):
    original = get_object_or_404(
        FeedPost.objects.select_related("author"),
        pk=post_id,
    )

    note = request.POST.get("content", "").strip()[:5000]

    shared = FeedPost.objects.create(
        author=request.user,
        content=note,
        shared_post=original,
    )

    _notify(
        original.author,
        request.user,
        FeedNotification.NotificationType.POST_SHARE,
        (
            f"{request.user.get_full_name() or request.user.username} "
            "shared your post."
        ),
        post=original,
    )

    messages.success(request, "Post shared to your feed.")

    return _social_redirect(
        request,
        "core:feed_post_detail",
        post_id=shared.pk,
    )


# =========================================================
# POST DETAIL
# =========================================================
@login_required
def feed_post_detail(request, post_id):
    # Get the post using the same visibility rules as the main feed.
    post = get_object_or_404(
        _feed_posts_for_user(request.user),
        pk=post_id,
    )

    # Current time and logged-in user's role.
    now = timezone.now()
    user_role = getattr(request.user, "role", "")

    # Get advertisements that are currently active and eligible
    # for the logged-in user's role.
    available_ads = (
        Advertisement.objects
        .filter(is_active=True)
        .filter(
            Q(starts_at__isnull=True) | Q(starts_at__lte=now),
            Q(ends_at__isnull=True) | Q(ends_at__gt=now),
        )
        .filter(
            Q(target_audience="")
            | Q(target_audience=user_role)
        )
        .order_by("-created_at")
    )

    # Ads for each sidebar.
    left_ads = available_ads.filter(
        placement=Advertisement.Placement.LEFT
    )[:2]

    right_ads = available_ads.filter(
        placement=Advertisement.Placement.RIGHT
    )[:2]

    context = {
        "post": post,
        "left_ads": left_ads,
        "right_ads": right_ads,
    }

    return render(
        request,
        "core/feed/detail.html",
        context,
    )

# =========================================================
# POST LIKES
# =========================================================

@login_required
def feed_post_likes(request, post_id):
    post = get_object_or_404(
        FeedPost.objects.select_related("author", "company"),
        pk=post_id,
    )

    likes = post.likes.select_related("user").order_by("-created_at")

    return render(
        request,
        "core/feed/likes.html",
        {
            "post": post,
            "likes": likes,
        },
    )


# =========================================================
# LIVE FEED UPDATES
# =========================================================

@login_required
@require_GET
def feed_live_updates(request):
    posts = _feed_posts_for_user(request.user)[:50]
    results = []

    for post in posts:
        latest_comments = list(
            post.comments
            .select_related("user")
            .order_by("-created_at")[:5]
        )

        results.append({
            "id": post.pk,
            "likes": post.likes.count(),
            "comments_count": post.comments.count(),
            "shares": post.shares.count(),
            "liked_by_me": post.liked_by_me,
            "comments": [
                {
                    "username": (
                        comment.user.get_full_name()
                        or comment.user.username
                    ),
                    "content": comment.content,
                    "created_at": comment.created_at.isoformat(),
                }
                for comment in reversed(latest_comments)
            ],
        })

    unread_count = FeedNotification.objects.filter(
        recipient=request.user,
        is_read=False,
    ).count()

    return JsonResponse({
        "posts": results,
        "unread_notifications": unread_count,
    })


# =========================================================
# NOTIFICATIONS
# =========================================================

@login_required
def feed_notifications(request):
    """List notifications; mark only a selected notification read on POST."""
    if request.method == "POST":
        notification_id = request.POST.get("notification_id", "").strip()
        if notification_id:
            notification = get_object_or_404(
                FeedNotification,
                pk=notification_id,
                recipient=request.user,
            )
            if not notification.is_read:
                notification.is_read = True
                notification.save(update_fields=["is_read"])
            messages.success(request, "Notification marked as read.")
        else:
            messages.info(request, "Open a notification to mark it as read.")
        return _social_redirect(request, "core:feed_notifications")

    notifications = (
        FeedNotification.objects.filter(recipient=request.user)
        .select_related("actor", "post", "connection_request")
        .order_by("-created_at")[:100]
    )
    return render(request, "core/feed/notifications.html", {"notifications": notifications})


@login_required
@require_POST
def notification_mark_read(request, notification_id):
    """Mark one notification as read, never another user's notification."""
    notification = get_object_or_404(
        FeedNotification,
        pk=notification_id,
        recipient=request.user,
    )
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=["is_read"])
    return _social_redirect(request, "core:feed_notifications")


# =========================================================
# FOLLOW / UNFOLLOW COMPANY
# =========================================================

@login_required
@require_POST
def company_follow_toggle(request, slug):
    company = get_object_or_404(
        Company,
        slug=slug,
        is_active=True,
    )

    follow, created = CompanyFollow.objects.get_or_create(
        user=request.user,
        company=company,
    )

    if created:
        messages.success(request, f"You are now following {company.name}.")
    else:
        follow.delete()
        messages.success(request, f"You unfollowed {company.name}.")

    return _social_redirect(
        request,
        "core:company_detail",
        slug=company.slug,
    )

from .models import ChatMessage

# =========================================================
# RBITEZONE CHAT
# Only accepted connections can message each other.
# =========================================================
import json

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models import ChatMessage, ConnectionRequest

import json

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models import ChatMessage, ConnectionRequest

User = get_user_model()


def _are_connected(user1, user2):
    """Check whether two different users have an accepted connection."""
    if not user1.is_authenticated or not user2.is_authenticated:
        return False

    if user1.pk == user2.pk:
        return False

    return ConnectionRequest.objects.filter(
        Q(sender=user1, recipient=user2)
        | Q(sender=user2, recipient=user1),
        status=ConnectionRequest.Status.ACCEPTED,
    ).exists()


def _chat_contact_profile(user):
    """Return optional headline and profile photo URL."""
    headline = ""
    photo_url = ""

    try:
        profile = user.professional_profile
        headline = getattr(profile, "headline", "") or ""

        photo = getattr(profile, "profile_photo", None)
        if photo:
            photo_url = photo.url
    except Exception:
        pass

    return headline, photo_url


def _chat_contact_name(user):
    return user.get_full_name().strip() or user.username or user.email


def _get_chat_contacts(user):
    """
    Retrieve accepted contacts, latest messages and unread counts.

    ConnectionRequest fields are sender and recipient.
    ChatMessage fields are sender and recipient.
    """
    connections = ConnectionRequest.objects.filter(
        Q(sender=user) | Q(recipient=user),
        status=ConnectionRequest.Status.ACCEPTED,
    ).select_related("sender", "recipient")

    contact_ids = set()

    for connection in connections:
        if connection.sender_id != user.pk:
            contact_ids.add(connection.sender_id)

        if connection.recipient_id != user.pk:
            contact_ids.add(connection.recipient_id)

    contacts = User.objects.filter(pk__in=contact_ids)
    result = []

    for contact in contacts:
        latest_message = (
            ChatMessage.objects.filter(
                Q(sender=user, recipient=contact)
                | Q(sender=contact, recipient=user)
            )
            .order_by("-created_at", "-pk")
            .first()
        )

        unread_count = ChatMessage.objects.filter(
            sender=contact,
            recipient=user,
            read_at__isnull=True,
        ).count()

        headline, photo_url = _chat_contact_profile(contact)

        contact.chat_name = _chat_contact_name(contact)
        contact.chat_headline = headline
        contact.chat_photo_url = photo_url
        contact.chat_latest_message = latest_message
        contact.chat_unread_count = unread_count
        contact.chat_latest_at = (
            latest_message.created_at if latest_message else None
        )

        result.append(contact)

    result.sort(
        key=lambda contact: (
            contact.chat_latest_at.timestamp()
            if contact.chat_latest_at
            else 0
        ),
        reverse=True,
    )

    return result


@login_required
def chat_home(request, user_id=None):
    contacts = _get_chat_contacts(request.user)
    search_query = request.GET.get("q", "").strip()

    if search_query:
        query = search_query.casefold()

        contacts = [
            contact
            for contact in contacts
            if query in contact.chat_name.casefold()
            or query in (contact.username or "").casefold()
            or query in (contact.email or "").casefold()
            or query in contact.chat_headline.casefold()
        ]

    selected_contact = None

    if user_id is not None:
        selected_contact = get_object_or_404(User, pk=user_id)

        if not _are_connected(request.user, selected_contact):
            return render(
                request,
                "core/chat/home.html",
                {
                    "contacts": contacts,
                    "selected_contact": None,
                    "chat_search_query": search_query,
                },
                status=403,
            )

        # Only mark messages from the currently selected contact as read.
        ChatMessage.objects.filter(
            sender=selected_contact,
            recipient=request.user,
            read_at__isnull=True,
        ).update(read_at=timezone.now())

        # Reload counts after marking the selected conversation as read.
        contacts = _get_chat_contacts(request.user)

        if search_query:
            query = search_query.casefold()

            contacts = [
                contact
                for contact in contacts
                if query in contact.chat_name.casefold()
                or query in (contact.username or "").casefold()
                or query in (contact.email or "").casefold()
                or query in contact.chat_headline.casefold()
            ]

    return render(
        request,
        "core/chat/home.html",
        {
            "contacts": contacts,
            "selected_contact": selected_contact,
            "chat_search_query": search_query,
        },
    )


@login_required
@require_GET
def chat_messages_api(request, user_id):
    """Return conversation messages and mark incoming messages as read."""
    other_user = get_object_or_404(User, pk=user_id)

    if not _are_connected(request.user, other_user):
        return JsonResponse(
            {"error": "You are not connected to this user."},
            status=403,
        )

    ChatMessage.objects.filter(
        sender=other_user,
        recipient=request.user,
        read_at__isnull=True,
    ).update(read_at=timezone.now())

    messages = ChatMessage.objects.filter(
        Q(sender=request.user, recipient=other_user)
        | Q(sender=other_user, recipient=request.user)
    ).order_by("created_at", "pk")

    results = [
        {
            "id": message.pk,
            "sender_id": message.sender_id,
            "recipient_id": message.recipient_id,
            "content": message.content,
            "created_at": message.created_at.isoformat(),
            "read": message.read_at is not None,
        }
        for message in messages
    ]

    return JsonResponse({"messages": results})


@login_required
@require_POST
def chat_send_message(request, user_id):
    """Send a message using JSON or a normal form POST."""
    recipient = get_object_or_404(User, pk=user_id)

    if not _are_connected(request.user, recipient):
        return JsonResponse(
            {"error": "You are not connected to this user."},
            status=403,
        )

    if request.content_type and "application/json" in request.content_type:
        try:
            payload = json.loads(request.body or "{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse(
                {"error": "Invalid JSON request."},
                status=400,
            )

        content = payload.get("content", "")
    else:
        content = request.POST.get("content", "")

    content = str(content).strip()

    if not content:
        return JsonResponse(
            {"error": "Message cannot be empty."},
            status=400,
        )

    if len(content) > 4000:
        return JsonResponse(
            {"error": "Message cannot exceed 4000 characters."},
            status=400,
        )

    message = ChatMessage.objects.create(
        sender=request.user,
        recipient=recipient,
        content=content,
    )

    return JsonResponse(
        {
            "success": True,
            "message": {
                "id": message.pk,
                "sender_id": message.sender_id,
                "recipient_id": message.recipient_id,
                "content": message.content,
                "created_at": message.created_at.isoformat(),
                "read": False,
            },
        },
        status=201,
    )


@login_required
@require_GET
def chat_sidebar_api(request):
    """Return sidebar contacts and each contact's unread count."""
    contacts = _get_chat_contacts(request.user)

    contact_data = []
    unread_total = 0

    for contact in contacts:
        latest_message = contact.chat_latest_message
        unread_count = contact.chat_unread_count
        unread_total += unread_count

        preview = ""
        latest_at = ""
        latest_sort = 0

        if latest_message:
            preview = " ".join(latest_message.content.split())

            if len(preview) > 60:
                preview = preview[:57] + "..."

            latest_at = latest_message.created_at.isoformat()
            latest_sort = latest_message.created_at.timestamp()

        contact_data.append(
            {
                "id": contact.pk,
                "name": contact.chat_name,
                "username": contact.username,
                "headline": contact.chat_headline,
                "photo_url": contact.chat_photo_url,
                "url": f"/chat/{contact.pk}/",
                "latest_preview": preview,
                "latest_at": latest_at,
                "has_message": latest_message is not None,
                "unread_count": unread_count,
                "latest_sort": latest_sort,
            }
        )

    return JsonResponse(
        {
            "contacts": contact_data,
            "unread_total": unread_total,
        }
    )


@login_required
@require_GET
def chat_unread_count_api(request):
    """Return total unread messages for the navigation badge."""
    unread_count = ChatMessage.objects.filter(
        recipient=request.user,
        read_at__isnull=True,
    ).count()

    return JsonResponse({"unread_count": unread_count})

import logging
from decimal import Decimal

import razorpay

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import (
    ProfessionalPremiumPlan,
    ProfessionalPremiumSubscription,
    ProfessionalPremiumPayment,
    ProfileView,
    ContactView,
)
from .services import (
    current_professional_premium,
    is_professional_premium,
    seed_professional_premium_plan,
)

logger = logging.getLogger(__name__)

def premium_plans(request):
    seed_professional_premium_plan()

    plans = ProfessionalPremiumPlan.objects.filter(is_active=True)

    subscription = (
        current_professional_premium(request.user)
        if request.user.is_authenticated
        else None
    )

    return render(
        request,
        "core/premium/plans.html",
        {
            "plans": plans,
            "subscription": subscription,
            "is_premium": subscription is not None,
        },
    )


@login_required
@require_POST
def premium_checkout(request, plan_id):
    plan = get_object_or_404(
        ProfessionalPremiumPlan,
        pk=plan_id,
        is_active=True,
    )

    # Active Premium is renewable; same-plan checkout is intentionally allowed.
    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        messages.error(request, "Online payments are not configured.")
        return redirect("core:premium_plans")

    client = razorpay.Client(
        auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
    )
    amount_paise = int(plan.price * Decimal("100"))

    try:
        order = client.order.create({
            "amount": amount_paise,
            "currency": plan.currency,
            "receipt": f"rbz-premium-{request.user.pk}-{uuid.uuid4().hex[:12]}",
            "notes": {
                "user_id": str(request.user.pk),
                "plan_id": str(plan.pk),
                "product": "RBiteZone Shared Premium",
            },
        })
    except Exception:
        logger.exception("Could not create Premium Razorpay order.")
        messages.error(request, "We couldn't start checkout. Please try again later.")
        return redirect("core:premium_plans")

    try:
        with transaction.atomic():
            pending_subscription = ProfessionalPremiumSubscription.objects.create(
                user=request.user,
                plan=plan,
                status=ProfessionalPremiumSubscription.Status.PENDING,
            )
            payment = ProfessionalPremiumPayment.objects.create(
                user=request.user,
                plan=plan,
                subscription=pending_subscription,
                amount=plan.price,
                currency=plan.currency,
                provider_order_id=order["id"],
                status=ProfessionalPremiumPayment.Status.CREATED,
            )
    except Exception:
        logger.exception("Could not save Premium checkout record.")
        messages.error(
            request,
            "Checkout could not be saved. Please contact support before retrying.",
        )
        return redirect("core:premium_plans")

    return render(
        request,
        "core/premium/checkout.html",
        {
            "plan": plan,
            "payment": payment,
            "razorpay_key_id": settings.RAZORPAY_KEY_ID,
            "razorpay_order_id": order["id"],
            "amount_paise": amount_paise,
            "currency": plan.currency,
            "user": request.user,
        },
    )

@login_required
@require_POST
def premium_verify_payment(request):
    order_id = request.POST.get("razorpay_order_id", "").strip()
    payment_id = request.POST.get("razorpay_payment_id", "").strip()
    signature = request.POST.get("razorpay_signature", "").strip()

    if not order_id or not payment_id or not signature:
        messages.error(request, "Payment verification details are missing.")
        return redirect("core:premium_plans")

    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        messages.error(request, "Online payments are not configured.")
        return redirect("core:premium_plans")

    payment = get_object_or_404(
        ProfessionalPremiumPayment.objects.select_related("plan", "subscription"),
        user=request.user,
        provider_order_id=order_id,
    )

    if payment.status == ProfessionalPremiumPayment.Status.PAID:
        messages.info(request, "This Premium payment was already processed.")
        return redirect("core:premium_dashboard")
    if payment.status != ProfessionalPremiumPayment.Status.CREATED:
        messages.error(request, "This payment cannot be processed. Please contact support.")
        return redirect("core:premium_plans")

    client = razorpay.Client(
        auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
    )
    try:
        client.utility.verify_payment_signature({
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": signature,
        })
        provider_payment = client.payment.fetch(payment_id)
        if provider_payment.get("order_id") != order_id:
            raise ValueError("Payment order does not match.")
        if provider_payment.get("status") != "captured":
            messages.warning(request, "Payment is not captured yet. Please wait for confirmation.")
            return redirect("core:premium_plans")
        if int(provider_payment.get("amount", 0)) != int(payment.amount * Decimal("100")):
            raise ValueError("Payment amount does not match.")
        if provider_payment.get("currency") != payment.currency:
            raise ValueError("Payment currency does not match.")
    except Exception:
        logger.exception("Premium payment verification failed for order %s", order_id)
        messages.error(
            request,
            "We couldn't confirm your payment. If money was deducted, contact support before paying again.",
        )
        return redirect("core:premium_plans")

    now = timezone.now()
    try:
        with transaction.atomic():
            locked_payment = (
                ProfessionalPremiumPayment.objects
                .select_for_update()
                .select_related("plan", "subscription")
                .get(pk=payment.pk, user=request.user)
            )
            if locked_payment.status == ProfessionalPremiumPayment.Status.PAID:
                messages.info(request, "This Premium payment was already processed.")
                return redirect("core:premium_dashboard")

            duplicate = ProfessionalPremiumPayment.objects.filter(
                provider_payment_id=payment_id,
                status=ProfessionalPremiumPayment.Status.PAID,
            ).exclude(pk=locked_payment.pk).exists()
            if duplicate:
                raise ValueError("Payment was already used.")

            current = (
                ProfessionalPremiumSubscription.objects.select_for_update()
                .filter(
                    user=request.user,
                    status=ProfessionalPremiumSubscription.Status.ACTIVE,
                    starts_at__lte=now,
                    ends_at__gt=now,
                )
                .order_by("-ends_at")
                .first()
            )

            if current and current.plan_id == locked_payment.plan_id:
                # Renew the current subscription, not the temporary checkout row.
                subscription = current
                starts_at = current.starts_at
                ends_at = current.ends_at + timedelta(
                    days=locked_payment.plan.duration_days
                )
            else:
                if current:
                    current.status = ProfessionalPremiumSubscription.Status.CANCELLED
                    current.save(update_fields=["status"])
                subscription = locked_payment.subscription
                starts_at = now
                ends_at = now + timedelta(days=locked_payment.plan.duration_days)

            placeholder = locked_payment.subscription
            if placeholder and placeholder.pk != subscription.pk:
                placeholder.status = ProfessionalPremiumSubscription.Status.CANCELLED
                placeholder.save(update_fields=["status"])

            subscription.plan = locked_payment.plan
            subscription.status = ProfessionalPremiumSubscription.Status.ACTIVE
            subscription.starts_at = starts_at
            subscription.ends_at = ends_at
            subscription.save(update_fields=["plan", "status", "starts_at", "ends_at"])

            locked_payment.provider_payment_id = payment_id
            locked_payment.provider_signature = signature
            locked_payment.status = ProfessionalPremiumPayment.Status.PAID
            locked_payment.paid_at = now
            locked_payment.subscription = subscription
            locked_payment.save(update_fields=[
                "provider_payment_id", "provider_signature", "status",
                "paid_at", "subscription",
            ])
    except Exception:
        logger.exception("Premium subscription activation failed for order %s", order_id)
        messages.error(
            request,
            "Your payment may have been captured, but Premium activation could not be confirmed. Please contact support before retrying.",
        )
        return redirect("core:premium_plans")

    if request.user.role == User.Role.TRAINER:
        sync_trainer_course_entitlements(request.user)

    messages.success(request, "Your RBiteZone Premium subscription is active.")
    return redirect("core:premium_dashboard")

@login_required
def premium_dashboard(request):
    subscription = current_professional_premium(request.user)

    # Get the shared profile owned by the logged-in user.
    profile = _get_shared_profile(request.user)

    # These models point to ProfessionalProfile through `profile`.
    profile_views = ProfileView.objects.filter(
        profile__user=request.user
    ).select_related("viewer").order_by("-viewed_at")

    contact_views = ContactView.objects.filter(
        profile__user=request.user
    ).select_related("viewer").order_by("-viewed_at")

    is_premium = subscription is not None

    # Free users get a preview; premium users see full history.
    if not is_premium:
        profile_views = profile_views[:3]
        contact_views = contact_views[:3]

    return render(
        request,
        "core/premium/dashboard.html",
        {
            "subscription": subscription,
            "is_premium": is_premium,
            "profile": profile,
            "profile_views": profile_views,
            "contact_views": contact_views,
            "profile_view_count": ProfileView.objects.filter(
                profile__user=request.user
            ).count(),
            "contact_view_count": ContactView.objects.filter(
                profile__user=request.user
            ).count(),
        },
    )


def record_profile_view(request, profile_owner):
    if request.user.is_authenticated and request.user.pk == profile_owner.pk:
        return

    profile = _get_shared_profile(profile_owner)

    ProfileView.objects.create(
        profile=profile,
        viewer=request.user if request.user.is_authenticated else None,
    )


def record_contact_view(request, profile_owner):
    if request.user.is_authenticated and request.user.pk == profile_owner.pk:
        return

    profile = _get_shared_profile(profile_owner)

    ContactView.objects.create(
        profile=profile,
        viewer=request.user if request.user.is_authenticated else None,
    )

# ============================================================
# RBITEZONE COURSES — IMPORTS
# ============================================================

import logging
import uuid
from decimal import Decimal

import razorpay

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import (
    FileResponse,
    Http404,
    HttpResponseForbidden,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models import (
    User,
    Course,
    CourseLesson,
    CourseEnrollment,
    CourseLessonProgress,
    CoursePayment,
)
from .forms import CourseForm, CourseLessonForm


course_logger = logging.getLogger(__name__)

def _trainer_can_create_course(user):
    """Shared Professional Premium grants trainers unlimited publishing."""
    return bool(
        getattr(user, "is_admin_created_trainer", False)
        or is_professional_premium(user)
    )

def _course_require_buyer(request):
    user = request.user

    if (
        not user.is_authenticated
        or not user.is_active
        or not user.is_approved
        or not user.email_verified
        or user.is_superuser
        or user.role == User.Role.SUPERUSER
    ):
        raise PermissionDenied(
            "A verified, approved account is required to purchase or enroll in courses."
        )


def _course_require_trainer(request):
    user = request.user

    if (
        not user.is_authenticated
        or not user.is_active
        or user.role != User.Role.TRAINER
        or not user.email_verified
    ):
        raise PermissionDenied(
            "A verified trainer account is required."
        )


def _course_razorpay_client():
    key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
    key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")

    if not key_id or not key_secret:
        return None

    return razorpay.Client(auth=(key_id, key_secret))


def _course_enrollment(user, course):
    if not user.is_authenticated:
        return None

    return CourseEnrollment.objects.filter(
        learner=user,
        course=course,
        status__in=[
            CourseEnrollment.Status.ACTIVE,
            CourseEnrollment.Status.COMPLETED,
        ],
    ).first()


def _course_progress_summary(enrollment):
    total = enrollment.course.lessons.count()

    completed = CourseLessonProgress.objects.filter(
        enrollment=enrollment,
        lesson__course=enrollment.course,
        is_completed=True,
    ).count()

    percent = round((completed / total) * 100) if total else 0

    return {
        "total_lessons": total,
        "completed_lessons": completed,
        "progress_percent": percent,
    }


# ============================================================
# PUBLIC COURSE CATALOG
# ============================================================

@require_GET
def course_catalog(request):
    courses = Course.objects.filter(
        is_published=True,
        premium_suspended=False,
    ).select_related("trainer")

    query = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    level = request.GET.get("level", "").strip()

    if query:
        courses = courses.filter(
            Q(title__icontains=query)
            | Q(subtitle__icontains=query)
            | Q(description__icontains=query)
            | Q(category__icontains=query)
        )

    if category:
        courses = courses.filter(category__iexact=category)

    if level in Course.Level.values:
        courses = courses.filter(level=level)

    categories = (
        Course.objects.filter(is_published=True, premium_suspended=False)
        .exclude(category="")
        .order_by("category")
        .values_list("category", flat=True)
        .distinct()
    )

    return render(
        request,
        "core/courses/catalog.html",
        {
            "courses": courses,
            "query": query,
            "category": category,
            "level": level,
            "categories": categories,
        },
    )


@require_GET
def course_detail(request, slug):
    course = get_object_or_404(
        Course.objects.prefetch_related("lessons"),
        slug=slug,
        is_published=True,
        premium_suspended=False,
    )

    enrollment = _course_enrollment(request.user, course)

    return render(
        request,
        "core/courses/detail.html",
        {
            "course": course,
            "enrollment": enrollment,
        },
    )


# ============================================================
# TRAINER COURSE CRUD
# ============================================================

from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_GET
from django.db.models import Count, Q

@login_required
@require_GET
def trainer_course_list(request):
    _course_require_trainer(request)
    sync_trainer_course_entitlements(request.user)

    courses = (
        Course.objects.filter(trainer=request.user)
        .annotate(
            annotated_lesson_count=Count("lessons", distinct=True),
            annotated_learner_count=Count(
                "enrollments",
                filter=Q(enrollments__status__in=[
                    CourseEnrollment.Status.ACTIVE,
                    CourseEnrollment.Status.COMPLETED,
                ]),
                distinct=True,
            ),
        )
        .order_by("-created_at")
    )
    return render(
        request,
        "core/courses/trainer_courses.html",
        {
            "courses": courses,
            "has_unlimited_access": _trainer_can_create_course(request.user),
            "published_course_count": Course.objects.filter(
                trainer=request.user, is_published=True, premium_suspended=False
            ).count(),
        },
    )

@login_required
def trainer_course_create(request):
    _course_require_trainer(request)
    sync_trainer_course_entitlements(request.user)

    has_unlimited_access = _trainer_can_create_course(request.user)
    published_count = Course.objects.filter(
        trainer=request.user, is_published=True, premium_suspended=False
    ).count()

    if not has_unlimited_access and published_count >= 1:
        messages.warning(
            request,
            "Your free plan allows one published course. Upgrade to Premium to publish more.",
        )
        return redirect("core:trainer_course_list")

    if request.method == "POST":
        form = CourseForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                sync_trainer_course_entitlements(request.user)
                published_count = Course.objects.select_for_update().filter(
                    trainer=request.user,
                    is_published=True,
                    premium_suspended=False,
                ).count()
                has_unlimited_access = _trainer_can_create_course(request.user)
                if not has_unlimited_access and published_count >= 1:
                    messages.warning(
                        request,
                        "Your free plan allows one published course. Upgrade to Premium to publish more.",
                    )
                    return redirect("core:trainer_course_list")

                course = form.save(commit=False)
                course.trainer = request.user
                course.is_published = True
                course.premium_suspended = False
                course.save()

            messages.success(request, "Course created and published successfully.")
            return redirect("core:trainer_course_edit", course_id=course.pk)
    else:
        form = CourseForm()

    return render(
        request,
        "core/courses/course_form.html",
        {
            "form": form,
            "heading": "Create a course",
            "course": None,
            "lessons": [],
            "course_count": published_count,
            "has_unlimited_access": has_unlimited_access,
        },
    )

@login_required
def trainer_course_edit(request, course_id):
    _course_require_trainer(request)
    sync_trainer_course_entitlements(request.user)

    course = get_object_or_404(Course, pk=course_id, trainer=request.user)

    if request.method == "POST":
        form = CourseForm(request.POST, request.FILES, instance=course)
        if form.is_valid():
            updated_course = form.save(commit=False)
            updated_course.trainer = request.user
            # Editing cannot bypass the plan-suspension state.
            if course.premium_suspended:
                updated_course.is_published = False
                updated_course.premium_suspended = True
            updated_course.save()
            messages.success(request, "Course updated successfully.")
            return redirect("core:trainer_course_edit", course_id=course.pk)
    else:
        form = CourseForm(instance=course)

    return render(
        request,
        "core/courses/course_form.html",
        {
            "form": form,
            "heading": "Edit course",
            "course": course,
            "lessons": course.lessons.all(),
            "has_unlimited_access": _trainer_can_create_course(request.user),
        },
    )

@login_required
@require_POST
def trainer_course_unpublish(request, course_id):
    _course_require_trainer(request)

    course = get_object_or_404(
        Course,
        pk=course_id,
        trainer=request.user,
    )
    course.is_published = False
    course.premium_suspended = False
    course.save(update_fields=["is_published", "premium_suspended", "updated_at"])

    messages.success(request, "Course unpublished.")
    return redirect("core:trainer_course_list")


# ============================================================
# TRAINER LESSON CRUD
# ============================================================

@login_required
def trainer_lesson_create(request, course_id):
    _course_require_trainer(request)

    course = get_object_or_404(
        Course,
        pk=course_id,
        trainer=request.user,
    )

    if request.method == "POST":
        form = CourseLessonForm(request.POST, request.FILES)

        if form.is_valid():
            lesson = form.save(commit=False)
            lesson.course = course

            # Never let a lesson be marked preview by accidental
            # default; trainer must explicitly select it.
            lesson.save()

            messages.success(request, "Lesson saved.")
            return redirect(
                "core:trainer_course_edit",
                course_id=course.pk,
            )
    else:
        form = CourseLessonForm(
            initial={"order": course.lessons.count() + 1}
        )

    return render(
        request,
        "core/courses/lesson_form.html",
        {
            "form": form,
            "heading": "Add lesson",
            "course": course,
        },
    )


@login_required
def trainer_lesson_edit(request, lesson_id):
    _course_require_trainer(request)

    lesson = get_object_or_404(
        CourseLesson.objects.select_related("course"),
        pk=lesson_id,
        course__trainer=request.user,
    )
    course = lesson.course

    if request.method == "POST":
        form = CourseLessonForm(
            request.POST,
            request.FILES,
            instance=lesson,
        )

        if form.is_valid():
            updated = form.save(commit=False)
            updated.course = course
            updated.save()

            messages.success(request, "Lesson updated.")
            return redirect(
                "core:trainer_course_edit",
                course_id=course.pk,
            )
    else:
        form = CourseLessonForm(instance=lesson)

    return render(
        request,
        "core/courses/lesson_form.html",
        {
            "form": form,
            "heading": "Edit lesson",
            "course": course,
            "lesson": lesson,
        },
    )


@login_required
@require_POST
def trainer_lesson_delete(request, lesson_id):
    _course_require_trainer(request)

    lesson = get_object_or_404(
        CourseLesson.objects.select_related("course"),
        pk=lesson_id,
        course__trainer=request.user,
    )
    course_id = lesson.course_id
    lesson.delete()

    messages.success(request, "Lesson deleted.")
    return redirect(
        "core:trainer_course_edit",
        course_id=course_id,
    )


# ============================================================
# FREE ENROLLMENT
# ============================================================


# ============================================================
# FREE ENROLLMENT
# ============================================================

@login_required
@require_POST
def course_enroll_free(request, slug):
    _course_require_buyer(request)

    course = get_object_or_404(
        Course,
        slug=slug,
        is_published=True,
        premium_suspended=False,
    )

    if not course.is_free and course.effective_price > Decimal("0.00"):
        messages.error(
            request,
            "This course requires payment before enrollment.",
        )
        return redirect("core:course_detail", slug=slug)

    enrollment, created = CourseEnrollment.objects.get_or_create(
        learner=request.user,
        course=course,
        defaults={"status": CourseEnrollment.Status.ACTIVE},
    )

    if enrollment.status in [
        CourseEnrollment.Status.REFUNDED,
        CourseEnrollment.Status.CANCELLED,
    ]:
        enrollment.status = CourseEnrollment.Status.ACTIVE
        enrollment.completed_at = None
        enrollment.save(update_fields=["status", "completed_at"])

    messages.success(
        request,
        "You are enrolled." if created else "You already have access.",
    )
    return redirect("core:course_learn", slug=slug)


# ============================================================
# PAID COURSE CHECKOUT
# ============================================================

@login_required
@require_POST
def course_purchase(request, slug):
    _course_require_buyer(request)

    course = get_object_or_404(
        Course,
        slug=slug,
        is_published=True,
        premium_suspended=False,
    )

    enrollment = _course_enrollment(request.user, course)

    if enrollment:
        return redirect("core:course_learn", slug=slug)

    amount = course.effective_price

    if course.is_free or amount <= Decimal("0.00"):
        enrollment, created = CourseEnrollment.objects.get_or_create(
            learner=request.user,
            course=course,
            defaults={"status": CourseEnrollment.Status.ACTIVE},
        )

        if enrollment.status in [
            CourseEnrollment.Status.REFUNDED,
            CourseEnrollment.Status.CANCELLED,
        ]:
            enrollment.status = CourseEnrollment.Status.ACTIVE
            enrollment.completed_at = None
            enrollment.save(update_fields=["status", "completed_at"])

        return redirect("core:course_learn", slug=slug)

    client = _course_razorpay_client()

    if client is None:
        messages.error(request, "Razorpay is not configured.")
        return redirect("core:course_detail", slug=slug)

    # Always calculate the amount on the server.
    amount_paise = int(amount * Decimal("100"))
    receipt = f"rbz-course-{uuid.uuid4().hex[:20]}"

    try:
        order = client.order.create({
            "amount": amount_paise,
            "currency": "INR",
            "receipt": receipt,
            "notes": {
                "course_id": str(course.pk),
                "learner_id": str(request.user.pk),
                "product": "RBiteZone Course",
            },
        })
    except Exception:
        course_logger.exception(
            "Course Razorpay order creation failed."
        )
        messages.error(
            request,
            "We couldn't start checkout. Please try again.",
        )
        return redirect("core:course_detail", slug=slug)

    try:
        payment = CoursePayment.objects.create(
            learner=request.user,
            course=course,
            amount=amount,
            currency="INR",
            provider_order_id=order["id"],
            status=CoursePayment.Status.CREATED,
        )
    except Exception:
        course_logger.exception("Could not save course payment.")
        messages.error(
            request,
            "Checkout could not be recorded. Please contact support.",
        )
        return redirect("core:course_detail", slug=slug)

    return render(
        request,
        "core/courses/checkout.html",
        {
            "course": course,
            "payment": payment,
            "razorpay_order_id": order["id"],
            "razorpay_key_id": settings.RAZORPAY_KEY_ID,
            "amount_paise": amount_paise,
            "currency": "INR",
        },
    )


# ============================================================
# RAZORPAY SERVER-SIDE PAYMENT VERIFICATION
# Same synchronous pattern as your job-plan payments.
# No webhook is required for this checkout flow.
# ============================================================

@login_required
@require_POST
@transaction.atomic
def course_verify_payment(request, slug):
    _course_require_buyer(request)

    course = get_object_or_404(
        Course.objects.select_for_update(),
        slug=slug,
        is_published=True,
        premium_suspended=False,
    )

    order_id = request.POST.get("razorpay_order_id", "").strip()
    payment_id = request.POST.get("razorpay_payment_id", "").strip()
    signature = request.POST.get("razorpay_signature", "").strip()

    if not order_id or not payment_id or not signature:
        messages.error(request, "Payment verification details are missing.")
        return redirect("core:course_detail", slug=slug)

    payment = get_object_or_404(
        CoursePayment.objects.select_for_update(),
        learner=request.user,
        course=course,
        provider_order_id=order_id,
    )

    if payment.status == CoursePayment.Status.PAID:
        CourseEnrollment.objects.get_or_create(
            learner=request.user,
            course=course,
            defaults={"status": CourseEnrollment.Status.ACTIVE},
        )
        return redirect("core:course_learn", slug=slug)

    if payment.status != CoursePayment.Status.CREATED:
        messages.error(request, "This payment cannot be processed.")
        return redirect("core:course_detail", slug=slug)

    client = _course_razorpay_client()
    if client is None:
        messages.error(request, "Razorpay is not configured.")
        return redirect("core:course_detail", slug=slug)

    try:
        client.utility.verify_payment_signature({
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": signature,
        })

        provider_payment = client.payment.fetch(payment_id)

        expected_amount = int(payment.amount * Decimal("100"))

        if provider_payment.get("order_id") != order_id:
            raise ValueError("Razorpay order mismatch.")

        if provider_payment.get("status") != "captured":
            raise ValueError("Payment is not captured.")

        if int(provider_payment.get("amount", 0)) != expected_amount:
            raise ValueError("Payment amount mismatch.")

        if provider_payment.get("currency") != payment.currency:
            raise ValueError("Payment currency mismatch.")

    except Exception:
        course_logger.exception("Course payment verification failed.")

        payment.status = CoursePayment.Status.FAILED
        payment.save(update_fields=["status"])

        messages.error(
            request,
            "Payment could not be verified. If money was deducted, "
            "please contact support.",
        )
        return redirect("core:course_detail", slug=slug)

    # Only grant access after verified captured payment.
    payment.provider_payment_id = payment_id
    payment.provider_signature = signature
    payment.status = CoursePayment.Status.PAID
    payment.paid_at = timezone.now()
    payment.save(update_fields=[
        "provider_payment_id",
        "provider_signature",
        "status",
        "paid_at",
    ])

    enrollment, created = CourseEnrollment.objects.get_or_create(
        learner=request.user,
        course=course,
        defaults={"status": CourseEnrollment.Status.ACTIVE},
    )

    if not created and enrollment.status in [
        CourseEnrollment.Status.REFUNDED,
        CourseEnrollment.Status.CANCELLED,
    ]:
        enrollment.status = CourseEnrollment.Status.ACTIVE
        enrollment.completed_at = None
        enrollment.save(update_fields=["status", "completed_at"])

    messages.success(request, "Payment verified. Your course is unlocked.")
    return redirect("core:course_learn", slug=slug)


# ============================================================
# MY LEARNING / PROGRESS DASHBOARD
# ============================================================

@login_required
@require_GET
def my_learning(request):
    _course_require_buyer(request)

    enrollments = (
        CourseEnrollment.objects.filter(
            learner=request.user,
            status__in=[
                CourseEnrollment.Status.ACTIVE,
                CourseEnrollment.Status.COMPLETED,
            ],
        )
        .select_related("course")
        .prefetch_related("course__lessons")
        .order_by("-enrolled_at")
    )

    learning_items = []

    for enrollment in enrollments:
        summary = _course_progress_summary(enrollment)
        learning_items.append({
            "enrollment": enrollment,
            **summary,
        })

    return render(
        request,
        "core/courses/my_learning.html",
        {"learning_items": learning_items},
    )


# ============================================================
# LEARNING VIEWER
# ============================================================
@login_required(login_url="core:login")
def course_learn(request, slug):
    course = get_object_or_404(
        Course.objects.prefetch_related("lessons"),
        slug=slug,
        is_published=True,
        premium_suspended=False,
    )

    enrollment = _course_enrollment(request.user, course)
    lesson_id = request.GET.get("lesson")

    if not enrollment:
        # Logged-in users can access preview lessons without enrollment.
        preview_lessons = course.lessons.filter(is_preview=True)

        if not preview_lessons.exists():
            messages.info(
                request,
                "Purchase or enroll to access this course.",
            )
            return redirect("core:course_detail", slug=slug)

        if lesson_id:
            current_lesson = get_object_or_404(
                preview_lessons,
                pk=lesson_id,
            )
        else:
            current_lesson = preview_lessons.first()

        completed_ids = []
        summary = {
            "total_lessons": course.lessons.count(),
            "completed_lessons": 0,
            "progress_percent": 0,
        }

    else:
        if enrollment.status not in [
            CourseEnrollment.Status.ACTIVE,
            CourseEnrollment.Status.COMPLETED,
        ]:
            raise PermissionDenied(
                "This enrollment is not active."
            )

        lessons = course.lessons.all()

        if lesson_id:
            current_lesson = get_object_or_404(
                lessons,
                pk=lesson_id,
            )
        else:
            last_progress = (
                CourseLessonProgress.objects.filter(
                    enrollment=enrollment,
                    is_completed=False,
                    lesson__course=course,
                )
                .select_related("lesson")
                .order_by("-updated_at")
                .first()
            )

            current_lesson = (
                last_progress.lesson
                if last_progress
                else lessons.first()
            )

        if current_lesson:
            CourseLessonProgress.objects.get_or_create(
                enrollment=enrollment,
                lesson=current_lesson,
                defaults={"started_at": timezone.now()},
            )

            CourseLessonProgress.objects.filter(
                enrollment=enrollment,
                lesson=current_lesson,
                started_at__isnull=True,
            ).update(started_at=timezone.now())

        completed_ids = list(
            CourseLessonProgress.objects.filter(
                enrollment=enrollment,
                is_completed=True,
            ).values_list("lesson_id", flat=True)
        )

        summary = _course_progress_summary(enrollment)

    if not current_lesson:
        messages.info(
            request,
            "Lessons for this course are coming soon.",
        )
        return redirect("core:course_detail", slug=slug)

    lesson_progress = None

    if enrollment:
        lesson_progress = CourseLessonProgress.objects.filter(
            enrollment=enrollment,
            lesson=current_lesson,
        ).first()

    return render(
        request,
        "core/courses/learn.html",
        {
            "course": course,
            "enrollment": enrollment,
            "current_lesson": current_lesson,
            "lessons": course.lessons.all(),
            "completed_ids": completed_ids,
            "lesson_progress": lesson_progress,
            **summary,
        },
    )

@login_required(login_url="core:login")
@require_GET
def course_lesson_file(request, lesson_id, kind):
    lesson = get_object_or_404(
        CourseLesson.objects.select_related("course"),
        pk=lesson_id,
        course__is_published=True,
        course__premium_suspended=False,
    )

    enrollment = _course_enrollment(
        request.user,
        lesson.course,
    )

    # Preview is allowed without enrollment, but never without login.
    if (
        not enrollment
        and not lesson.is_preview
    ):
        raise PermissionDenied(
            "Enroll in this course to access this lesson."
        )

    if enrollment and enrollment.status not in [
        CourseEnrollment.Status.ACTIVE,
        CourseEnrollment.Status.COMPLETED,
    ]:
        raise PermissionDenied(
            "Your enrollment is not active."
        )

    if kind == "video":
        if lesson.content_type != CourseLesson.ContentType.VIDEO:
            raise Http404(
                "This lesson does not contain a video."
            )

        file_field = lesson.video_file
        content_type = "video/mp4"
        as_attachment = False

    elif kind == "pdf":
        if lesson.content_type != CourseLesson.ContentType.PDF:
            raise Http404(
                "This lesson does not contain a PDF."
            )

        file_field = lesson.pdf_file
        content_type = "application/pdf"

        download_requested = (
            request.GET.get("download") == "1"
        )

        if download_requested and not lesson.allow_pdf_download:
            raise PermissionDenied(
                "PDF downloads are disabled."
            )

        as_attachment = download_requested

    else:
        raise Http404("Unsupported file type.")

    if not file_field:
        raise Http404("Lesson file is missing.")

    try:
        response = FileResponse(
            file_field.open("rb"),
            content_type=content_type,
            as_attachment=as_attachment,
            filename=file_field.name.rsplit("/", 1)[-1],
        )
    except (OSError, ValueError):
        raise Http404(
            "Lesson file could not be opened."
        )

    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = (
        "private, no-store, no-cache, must-revalidate"
    )
    response["Pragma"] = "no-cache"
    response["Referrer-Policy"] = "same-origin"

    return response
# ============================================================
# MARK LESSON COMPLETE
# ============================================================

@login_required
@require_POST
def course_mark_lesson_complete(request, lesson_id):
    _course_require_buyer(request)

    lesson = get_object_or_404(
        CourseLesson.objects.select_related("course"),
        pk=lesson_id,
        course__is_published=True,
        course__premium_suspended=False,
    )

    enrollment = get_object_or_404(
        CourseEnrollment,
        learner=request.user,
        course=lesson.course,
        status__in=[
            CourseEnrollment.Status.ACTIVE,
            CourseEnrollment.Status.COMPLETED,
        ],
    )

    progress, _ = CourseLessonProgress.objects.get_or_create(
        enrollment=enrollment,
        lesson=lesson,
    )

    now = timezone.now()
    progress.is_completed = True
    progress.completed_at = now
    if not progress.started_at:
        progress.started_at = now
    progress.save()

    total_lessons = lesson.course.lessons.count()
    completed_lessons = CourseLessonProgress.objects.filter(
        enrollment=enrollment,
        lesson__course=lesson.course,
        is_completed=True,
    ).count()

    if total_lessons and completed_lessons >= total_lessons:
        enrollment.status = CourseEnrollment.Status.COMPLETED
        enrollment.completed_at = now
        enrollment.save(update_fields=["status", "completed_at"])

    messages.success(request, "Lesson marked as completed.")
        
    # Call this after the lesson has been marked complete.
    certificate = ensure_course_certificate(enrollment)

    if certificate:
        messages.success(
            request,
            "Congratulations! You have completed the course and earned your certificate.",
        )

    return redirect(
        f"{redirect('core:course_learn', slug=lesson.course.slug).url}"
        f"?lesson={lesson.pk}"
    )


# ============================================================
# SAVE VIDEO POSITION
# ============================================================

@login_required
@require_POST
def course_lesson_position(request, lesson_id):
    _course_require_buyer(request)

    lesson = get_object_or_404(
        CourseLesson.objects.select_related("course"),
        pk=lesson_id,
        course__is_published=True,
        course__premium_suspended=False,
    )

    enrollment = get_object_or_404(
        CourseEnrollment,
        learner=request.user,
        course=lesson.course,
        status__in=[
            CourseEnrollment.Status.ACTIVE,
            CourseEnrollment.Status.COMPLETED,
        ],
    )

    if lesson.content_type != CourseLesson.ContentType.VIDEO:
        return JsonResponse(
            {"ok": False, "error": "Not a video lesson."},
            status=400,
        )

    try:
        seconds = int(request.POST.get("seconds", "0"))
    except (TypeError, ValueError):
        return JsonResponse(
            {"ok": False, "error": "Invalid video position."},
            status=400,
        )

    seconds = max(0, min(seconds, 24 * 60 * 60))

    progress, _ = CourseLessonProgress.objects.get_or_create(
        enrollment=enrollment,
        lesson=lesson,
    )
    progress.last_position_seconds = seconds

    if not progress.started_at:
        progress.started_at = timezone.now()

    progress.save(update_fields=[
        "last_position_seconds",
        "started_at",
        "updated_at",
    ])

    return JsonResponse({
        "ok": True,
        "seconds": progress.last_position_seconds,
    })


import io
import re
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, A4
from reportlab.pdfgen import canvas

from .forms import CourseDiscountForm, CertificateSettingsForm
from .models import (
    Course,
    CourseEnrollment,
    CourseLessonProgress,
    CertificateSettings,
    CourseCertificate,
)


# ============================================================
# SHARED CERTIFICATE HELPERS
# ============================================================

def get_certificate_settings():
    """
    Return the platform's certificate configuration.

    The first call creates default settings if none exist.
    """
    obj, _ = CertificateSettings.objects.get_or_create(
        pk=1,
        defaults={"organization_name": "RBiteZone"},
    )
    return obj


def ensure_course_certificate(enrollment):
    """
    Issue a certificate only after every lesson is completed.

    This helper is idempotent: repeated calls won't create
    duplicate certificates.
    """
    if enrollment.status not in (
        CourseEnrollment.Status.ACTIVE,
        CourseEnrollment.Status.COMPLETED,
    ):
        return None

    total_lessons = enrollment.course.lessons.count()

    # Don't issue certificates for empty courses.
    if total_lessons == 0:
        return None

    completed_count = CourseLessonProgress.objects.filter(
        enrollment=enrollment,
        lesson__course=enrollment.course,
        is_completed=True,
    ).count()

    if completed_count < total_lessons:
        return None

    from django.db import transaction

    with transaction.atomic():
        enrollment = (
            CourseEnrollment.objects.select_for_update()
            .select_related("learner", "course")
            .get(pk=enrollment.pk)
        )

        if enrollment.status not in (
            CourseEnrollment.Status.ACTIVE,
            CourseEnrollment.Status.COMPLETED,
        ):
            return None

        settings_obj = get_certificate_settings()

        learner_name = (
            enrollment.learner.get_full_name().strip()
            or enrollment.learner.get_username()
        )

        organization = (
            enrollment.course.certificate_organization_override.strip()
            or settings_obj.organization_name
        )

        certificate, created = CourseCertificate.objects.get_or_create(
            professional=enrollment.learner,
            course=enrollment.course,
            defaults={
                "organization_name": organization,
                "course_title": enrollment.course.title,
                "learner_name": learner_name,
            },
        )

        if enrollment.status != CourseEnrollment.Status.COMPLETED:
            enrollment.status = CourseEnrollment.Status.COMPLETED
            enrollment.completed_at = timezone.now()
            enrollment.save(
                update_fields=["status", "completed_at"]
            )

        return certificate


def _certificate_for_user_or_404(request, certificate_id):
    """
    A certificate owner or a Platform Superuser can view its PDF.
    """
    certificate = get_object_or_404(
        CourseCertificate.objects.select_related(
            "professional", "course"
        ),
        certificate_id=certificate_id,
    )

    if (
        certificate.professional_id != request.user.pk
        and not request.user.is_superuser
    ):
        raise Http404("Certificate not found.")

    return certificate


# ============================================================
# COURSE DETAIL
# ============================================================

@require_GET
def course_detail(request, slug):
    course = get_object_or_404(
        Course.objects.prefetch_related("lessons"),
        slug=slug,
        is_published=True,
        premium_suspended=False,
    )

    enrollment = None

    if request.user.is_authenticated:
        enrollment = _course_enrollment(request.user, course)

    return render(
        request,
        "core/courses/detail.html",
        {
            "course": course,
            "enrollment": enrollment,
        },
    )


# ============================================================
# TRAINER / SUPERUSER DISCOUNT MANAGEMENT
# ============================================================

@login_required(login_url="core:login")
@require_http_methods(["GET", "POST"])
def course_discount_edit(request, slug):
    course = get_object_or_404(Course, slug=slug)

    allowed = (
        request.user.is_superuser
        or (
            getattr(request.user, "role", "") == "TRAINER"
            and course.trainer_id == request.user.pk
        )
    )

    if not allowed:
        raise PermissionDenied(
            "You cannot edit this course's discount."
        )

    if request.method == "POST":
        form = CourseDiscountForm(
            request.POST,
            instance=course,
        )

        if form.is_valid():
            form.save()
            messages.success(
                request,
                "Course discount settings saved.",
            )
            return redirect(
                "core:course_detail",
                slug=course.slug,
            )
    else:
        form = CourseDiscountForm(instance=course)

    return render(
        request,
        "core/courses/discount_form.html",
        {
            "course": course,
            "form": form,
        },
    )


# ============================================================
# CERTIFICATE SETTINGS — PLATFORM SUPERUSER ONLY
# ============================================================

@login_required(login_url="core:login")
@require_http_methods(["GET", "POST"])
def certificate_settings_edit(request):
    if not request.user.is_superuser:
        raise PermissionDenied(
            "Only the Platform Superuser can change certificate settings."
        )

    certificate_settings = get_certificate_settings()

    if request.method == "POST":
        form = CertificateSettingsForm(
            request.POST,
            request.FILES,
            instance=certificate_settings,
        )

        if form.is_valid():
            form.save()
            messages.success(
                request,
                "Certificate branding settings saved.",
            )
            return redirect("core:certificate_settings")
    else:
        form = CertificateSettingsForm(
            instance=certificate_settings
        )

    return render(
        request,
        "core/certificates/settings.html",
        {
            "form": form,
            "certificate_settings": certificate_settings,
        },
    )


# ============================================================
# MY CERTIFICATES
# ============================================================

@login_required(login_url="core:login")
@require_GET
def my_certificates(request):
    certificates = (
        CourseCertificate.objects
        .filter(professional=request.user)
        .select_related("course")
        .order_by("-issued_at")
    )

    return render(
        request,
        "core/certificates/my_certificates.html",
        {"certificates": certificates},
    )


# ============================================================
# PUBLIC CERTIFICATE VERIFICATION
# ============================================================

@require_GET
def certificate_verify(request, certificate_id):
    certificate = get_object_or_404(
        CourseCertificate.objects.select_related("course"),
        certificate_id=certificate_id,
    )

    return render(
        request,
        "core/certificates/verify.html",
        {
            "certificate": certificate,
            "is_valid_certificate": True,
        },
    )


# ============================================================
# CERTIFICATE PDF DOWNLOAD
# ============================================================

@login_required(login_url="core:login")
@require_GET
def certificate_download(request, certificate_id):
    certificate = _certificate_for_user_or_404(
        request,
        certificate_id,
    )

    certificate_settings = get_certificate_settings()

    buffer = io.BytesIO()
    page_size = landscape(A4)
    page_width, page_height = page_size

    pdf = canvas.Canvas(buffer, pagesize=page_size)

    # Background and border
    pdf.setFillColor(colors.HexColor("#FFFFFF"))
    pdf.rect(0, 0, page_width, page_height, fill=1, stroke=0)

    accent = certificate_settings.accent_color or "#176B55"

    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", accent):
        accent = "#176B55"

    pdf.setStrokeColor(colors.HexColor(accent))
    pdf.setLineWidth(4)
    pdf.rect(24, 24, page_width - 48, page_height - 48)

    pdf.setStrokeColor(colors.HexColor("#D7C28A"))
    pdf.setLineWidth(1)
    pdf.rect(33, 33, page_width - 66, page_height - 66)

    # Optional organization logo
    if certificate_settings.organization_logo:
        try:
            from reportlab.lib.utils import ImageReader

            logo = ImageReader(
                certificate_settings.organization_logo.open("rb")
            )
            pdf.drawImage(
                logo,
                55,
                page_height - 100,
                width=70,
                height=55,
                preserveAspectRatio=True,
                anchor="c",
                mask="auto",
            )
        except (OSError, ValueError):
            pass

    pdf.setFillColor(colors.HexColor(accent))
    pdf.setFont("Helvetica-Bold", 17)
    pdf.drawCentredString(
        page_width / 2,
        page_height - 75,
        certificate.organization_name,
    )

    pdf.setFillColor(colors.HexColor("#B28B3D"))
    pdf.setFont("Helvetica-Bold", 28)
    pdf.drawCentredString(
        page_width / 2,
        page_height - 145,
        certificate_settings.certificate_title,
    )

    pdf.setFillColor(colors.HexColor("#475569"))
    pdf.setFont("Helvetica", 13)
    pdf.drawCentredString(
        page_width / 2,
        page_height - 190,
        "This certificate is proudly presented to",
    )

    pdf.setFillColor(colors.HexColor("#173B31"))
    pdf.setFont("Helvetica-Bold", 27)
    pdf.drawCentredString(
        page_width / 2,
        page_height - 235,
        certificate.learner_name[:100],
    )

    pdf.setFillColor(colors.HexColor("#475569"))
    pdf.setFont("Helvetica", 12)
    pdf.drawCentredString(
        page_width / 2,
        page_height - 275,
        "for successfully completing the course",
    )

    pdf.setFillColor(colors.HexColor(accent))
    pdf.setFont("Helvetica-Bold", 19)
    pdf.drawCentredString(
        page_width / 2,
        page_height - 310,
        certificate.course_title[:120],
    )

    description = certificate_settings.certificate_description.strip()

    if description:
        pdf.setFillColor(colors.HexColor("#475569"))
        pdf.setFont("Helvetica", 10)
        pdf.drawCentredString(
            page_width / 2,
            page_height - 340,
            description[:180],
        )

    issued_date = timezone.localtime(
        certificate.issued_at
    ).strftime("%d %B %Y")

    pdf.setFillColor(colors.HexColor("#475569"))
    pdf.setFont("Helvetica", 10)
    pdf.drawString(65, 85, f"Issued: {issued_date}")

    pdf.setFont("Helvetica", 8)
    pdf.drawString(
        65,
        65,
        f"Certificate ID: {certificate.certificate_id}",
    )

    verify_url = request.build_absolute_uri(
        reverse(
            "core:certificate_verify",
            kwargs={"certificate_id": certificate.certificate_id},
        )
    )

    pdf.setFont("Helvetica", 8)
    pdf.drawString(65, 48, f"Verify: {verify_url[:130]}")

    if certificate_settings.signatory_name:
        pdf.setFillColor(colors.HexColor("#173B31"))
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawRightString(
            page_width - 65,
            85,
            certificate_settings.signatory_name[:100],
        )

        if certificate_settings.signatory_designation:
            pdf.setFont("Helvetica", 9)
            pdf.drawRightString(
                page_width - 65,
                68,
                certificate_settings.signatory_designation[:100],
            )

    pdf.showPage()
    pdf.save()

    buffer.seek(0)

    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/pdf",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="certificate-{certificate.certificate_id}.pdf"'
    )
    response["Cache-Control"] = "private, no-store"

    return response

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from core.external_jobs import (
    get_external_jobs,
    delete_oldest_external_jobs,
)

@login_required
@user_passes_test(lambda user: user.is_superuser)
@require_http_methods(["GET", "POST"])
def external_jobs_management(request):
    if request.method == "POST":
        raw_count = request.POST.get("delete_count", "").strip()

        try:
            if not raw_count.isdigit() or int(raw_count) < 1:
                raise ValueError(
                    "Enter a whole number greater than zero."
                )

            result = delete_oldest_external_jobs(int(raw_count))

            if result["deleted"] == 0:
                messages.info(request, "There are no external jobs to delete.")
            else:
                messages.success(
                    request,
                    f"Deleted {result['deleted']} external jobs. "
                    f"{result['remaining']} jobs remain."
                )

        except ValueError as exc:
            messages.error(request, str(exc))

        return redirect("core:external_jobs_management")

    jobs = get_external_jobs()

    return render(
        request,
        "core/superuser/external_jobs_management.html",
        {
            "total_external_jobs": len(jobs),
            "external_jobs": jobs[:50],
        },
    )

def _saved_job_redirect(request):
    next_url = request.POST.get("next", "").strip()

    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)

    return redirect("core:saved_jobs")


@login_required
@require_POST
def saved_job_toggle(request, job_id):

    if request.user.role != User.Role.PROFESSIONAL:
        return HttpResponseForbidden(
            "Only professionals can save jobs."
        )

    # Match the conditions used by the job listing.
    job = get_object_or_404(
        JobPosting.objects.select_related("company"),
        pk=job_id,
        status=JobPosting.Status.PUBLISHED,
        company__is_active=True,
    )

    saved = SavedJob.objects.filter(
        user=request.user,
        job=job,
    ).first()

    if saved:
        saved.delete()
        messages.success(request, "Job removed from saved jobs.")
    else:
        SavedJob.objects.create(
            user=request.user,
            job=job,
        )
        messages.success(request, "Job saved successfully.")

    return _saved_job_redirect(request)


@login_required
@require_POST
def saved_external_job_toggle(request):

    if request.user.role != User.Role.PROFESSIONAL:
        return HttpResponseForbidden(
            "Only professionals can save jobs."
        )

    external_job_id = request.POST.get(
        "external_job_id", ""
    ).strip()

    if not external_job_id:
        messages.error(request, "Invalid external job.")
        return _saved_job_redirect(request)

    # Revalidate against the actual external feed.
    external_job = next(
        (
            item for item in get_external_jobs()
            if str(item.get("id", "")) == external_job_id
        ),
        None,
    )

    if not external_job:
        messages.error(
            request,
            "This external job is no longer available."
        )
        return _saved_job_redirect(request)

    apply_url = str(
        external_job.get("apply_url") or ""
    ).strip()

    if not apply_url.startswith("https://"):
        messages.error(request, "Invalid external application URL.")
        return _saved_job_redirect(request)

    source = str(
        external_job.get("source") or "External"
    ).strip()

    saved = SavedJob.objects.filter(
        user=request.user,
        job__isnull=True,
        external_source=source,
        external_job_id=external_job_id,
    ).first()

    if saved:
        saved.delete()
        messages.success(
            request,
            "External job removed from saved jobs."
        )
    else:
        SavedJob.objects.create(
            user=request.user,
            job=None,
            external_job_id=external_job_id,
            external_source=source,
            external_title=str(
                external_job.get("title") or ""
            )[:255],
            external_company=str(
                external_job.get("company_name") or ""
            )[:255],
            external_location=str(
                external_job.get("location") or ""
            )[:255],
            external_apply_url=apply_url,
            external_description=str(
                external_job.get("description") or ""
            ),
        )
        messages.success(
            request,
            "External job saved successfully."
        )

    return _saved_job_redirect(request)

@login_required
def saved_jobs_list(request):

    if request.user.role != User.Role.PROFESSIONAL:
        return HttpResponseForbidden(
            "Only professionals can view saved jobs."
        )

    saved_jobs = (
        SavedJob.objects
        .filter(user=request.user)
        .select_related("job", "job__company")
        .order_by("-saved_at")
    )

    return render(
        request,
        "core/jobs/saved_jobs.html",
        {
            "saved_jobs": saved_jobs,
        },
    )
@login_required
def job_alerts(request):
    
    if request.method == "POST":
        alert_id = request.POST.get("alert_id")

        if alert_id:
            alert = get_object_or_404(
                JobAlert,
                pk=alert_id,
                user=request.user,
            )

            if "delete" in request.POST:
                alert.delete()
                messages.success(request, "Job alert deleted.")
            else:
                alert.is_active = not alert.is_active
                alert.save(update_fields=["is_active"])
                messages.success(request, "Job alert status updated.")

        else:
            JobAlert.objects.create(
                user=request.user,
                name=request.POST.get("name", "").strip()
                    or "My job alert",
                keywords=request.POST.get("keywords", "").strip(),
                location=request.POST.get("location", "").strip(),
                source=request.POST.get("source", "").strip(),
            )

            messages.success(request, "Job alert created.")

        return redirect("core:job_alerts")

    available_sources = sorted({
        str(job.get("source"))
        for job in get_external_jobs()
        if job.get("source")
    })

    return render(
        request,
        "core/jobs/alerts.html",
        {
            "alerts": JobAlert.objects.filter(user=request.user),
            "available_sources": available_sources,
        },
    )

@login_required
def company_moderation(request):
    if not (
        request.user.is_superuser
        or request.user.role == User.Role.SUPERUSER
    ):
        return HttpResponseForbidden(
            "Platform administrator access required."
        )

    companies = (
        Company.objects
        .select_related("created_by")
        .order_by("is_verified", "-created_at")
    )

    return render(
        request,
        "core/superuser/company_moderation.html",
        {"companies": companies},
    )


@login_required
@require_POST
def company_moderation_action(request, company_id):
    if not (
        request.user.is_superuser
        or request.user.role == User.Role.SUPERUSER
    ):
        return HttpResponseForbidden(
            "Platform administrator access required."
        )

    company = get_object_or_404(Company, pk=company_id)
    action = request.POST.get("action")

    if action == "verify":
        company.is_verified = True
        company.is_active = True
        company.save(
            update_fields=["is_verified", "is_active", "updated_at"]
        )
        messages.success(request, f"{company.name} has been verified.")

    elif action == "unverify":
        company.is_verified = False
        company.save(
            update_fields=["is_verified", "updated_at"]
        )
        messages.success(
            request,
            f"{company.name} verification was revoked.",
        )

    elif action == "suspend":
        company.is_active = False
        company.save(update_fields=["is_active", "updated_at"])
        messages.success(request, f"{company.name} has been suspended.")

    elif action == "restore":
        company.is_active = True
        company.save(update_fields=["is_active", "updated_at"])
        messages.success(request, f"{company.name} has been restored.")

    else:
        messages.error(request, "Invalid moderation action.")

    return redirect("core:company_moderation")

# ============================================================
# RBITEZONE — SHARED ROLE-BASED ANALYTICS
# Add to core/views.py
# ============================================================

import json
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum, Q
from django.db.models.functions import TruncMonth
from django.http import HttpResponseForbidden
from django.shortcuts import render
from django.utils import timezone


@login_required
def analytics_dashboard(request):

    # Import locally to avoid disturbing existing imports.
    from .models import (
        User,
        ProfessionalProfile,
        ProfileView,
        ContactView,
        ConnectionRequest,
        FeedPost,
        Company,
        CompanyMembership,
        JobPosting,
        JobApplication,
        Course,
        CourseEnrollment,
        CourseLessonProgress,
        CoursePayment,
        CompanySubscription,
        ProfessionalPremiumSubscription,
    )

    user = request.user
    role = user.role

    is_admin = (
        user.is_superuser
        or role == User.Role.SUPERUSER
    )

    if role not in [
        User.Role.PROFESSIONAL,
        User.Role.RECRUITER,
        User.Role.TRAINER,
        User.Role.SUPERUSER,
    ] and not user.is_superuser:
        return HttpResponseForbidden(
            "You do not have permission to view analytics."
        )

    now = timezone.now()
    six_months_ago = now - timedelta(days=180)

    # --------------------------------------------------------
    # COMMON HELPERS
    # --------------------------------------------------------

    def month_labels():
        labels = []
        for offset in range(5, -1, -1):
            month_date = (
                now.replace(day=1)
                - timedelta(days=offset * 30)
            )
            labels.append(
                month_date.strftime("%b %Y")
            )
        return labels

    def monthly_counts(queryset, date_field):
        """
        Returns six monthly counts.
        date_field must be a valid model DateTimeField name.
        """
        rows = (
            queryset
            .filter(**{
                f"{date_field}__gte": six_months_ago
            })
            .annotate(
                month=TruncMonth(date_field)
            )
            .values("month")
            .annotate(total=Count("id"))
            .order_by("month")
        )

        result = {}

        for row in rows:
            if row["month"]:
                key = row["month"].strftime("%Y-%m")
                result[key] = row["total"]

        labels = []
        values = []

        for offset in range(5, -1, -1):
            month_date = (
                now.replace(day=1)
                - timedelta(days=offset * 30)
            )
            key = month_date.strftime("%Y-%m")

            labels.append(
                month_date.strftime("%b %Y")
            )
            values.append(result.get(key, 0))

        return labels, values

    def json_data(value):
        return json.dumps(value)

    # --------------------------------------------------------
    # COMMON TEMPLATE CONTEXT
    # --------------------------------------------------------

    context = {
        "role": role,
        "is_admin": is_admin,
        "is_professional": role == User.Role.PROFESSIONAL,
        "is_recruiter": role == User.Role.RECRUITER,
        "is_trainer": role == User.Role.TRAINER,
        "page_title": "Platform Analytics" if is_admin else "My Analytics",
    }

    # --------------------------------------------------------
    # SUPERUSER — PLATFORM ANALYTICS
    # --------------------------------------------------------

    if is_admin:

        users = User.objects.all()

        role_labels = [
            "Professionals",
            "Recruiters",
            "Trainers",
            "Superusers",
        ]

        role_values = [
            users.filter(
                role=User.Role.PROFESSIONAL
            ).count(),

            users.filter(
                role=User.Role.RECRUITER
            ).count(),

            users.filter(
                role=User.Role.TRAINER
            ).count(),

            users.filter(
                role=User.Role.SUPERUSER
            ).count(),
        ]

        registration_labels, registration_values = (
            monthly_counts(users, "created_at")
        )

        applications = JobApplication.objects.all()

        application_statuses = [
            JobApplication.Status.SUBMITTED,
            JobApplication.Status.IN_REVIEW,
            JobApplication.Status.SHORTLISTED,
            JobApplication.Status.INTERVIEW,
            JobApplication.Status.OFFERED,
            JobApplication.Status.REJECTED,
        ]

        application_values = [
            applications.filter(
                status=status
            ).count()
            for status in application_statuses
        ]

        application_labels = [
            "Submitted",
            "In review",
            "Shortlisted",
            "Interview",
            "Offered",
            "Rejected",
        ]

        paid_company_revenue = (
            CompanySubscription.objects
            .filter(
                status=CompanySubscription.Status.ACTIVE
            )
            .aggregate(total=Sum("plan__price"))
            ["total"] or 0
        )

        course_revenue = (
            CoursePayment.objects
            .filter(
                status=CoursePayment.Status.PAID
            )
            .aggregate(total=Sum("amount"))
            ["total"] or 0
        )

        # Premium payments are included only when paid.
        premium_revenue = (
            ProfessionalPremiumSubscription.objects
            .filter(
                status=ProfessionalPremiumSubscription.Status.ACTIVE
            )
            .aggregate(total=Sum("plan__price"))
            ["total"] or 0
        )

        context.update({
            "kpis": [
                {
                    "label": "Total users",
                    "value": users.count(),
                    "icon": "users",
                },
                {
                    "label": "Active users",
                    "value": users.filter(
                        is_active=True
                    ).count(),
                    "icon": "user-check",
                },
                {
                    "label": "Companies",
                    "value": Company.objects.count(),
                    "icon": "building-2",
                },
                {
                    "label": "Total jobs",
                    "value": JobPosting.objects.count(),
                    "icon": "briefcase-business",
                },
                {
                    "label": "Applications",
                    "value": applications.count(),
                    "icon": "file-check",
                },
                {
                    "label": "Courses",
                    "value": Course.objects.count(),
                    "icon": "graduation-cap",
                },
                {
                    "label": "Course enrollments",
                    "value": CourseEnrollment.objects.count(),
                    "icon": "book-open",
                },
                {
                    "label": "Verified companies",
                    "value": Company.objects.filter(
                        is_verified=True
                    ).count(),
                    "icon": "badge-check",
                },
            ],

            "role_chart_labels": json_data(role_labels),
            "role_chart_values": json_data(role_values),

            "trend_labels": json_data(registration_labels),
            "trend_values": json_data(registration_values),

            "application_labels": json_data(
                application_labels
            ),
            "application_values": json_data(
                application_values
            ),

            "revenue_company": paid_company_revenue,
            "revenue_courses": course_revenue,
            "revenue_premium": premium_revenue,

            "recent_users": users.order_by(
                "-created_at"
            )[:8],

            "recent_applications": (
                applications
                .select_related(
                    "applicant",
                    "job",
                    "job__company",
                )
                .order_by("-applied_at")[:8]
            ),
        })

        return render(
            request,
            "core/analytics/dashboard.html",
            context,
        )

    # --------------------------------------------------------
    # COMMON PROFESSIONAL ANALYTICS
    # Used by Professional, Recruiter and Trainer
    # --------------------------------------------------------

    profile, _ = ProfessionalProfile.objects.get_or_create(
        user=user
    )

    is_premium = ProfessionalPremiumSubscription.objects.filter(
        user=user,
        status=ProfessionalPremiumSubscription.Status.ACTIVE,
        starts_at__lte=now,
        ends_at__gt=now,
    ).exists()

    profile_views = ProfileView.objects.filter(
        profile=profile
    )

    contact_views = ContactView.objects.filter(
        profile=profile
    )

    profile_view_count = profile_views.count()
    contact_view_count = contact_views.count()

    # Free accounts get only three viewer records.
    profile_view_records = (
        profile_views.select_related("viewer")
        .order_by("-viewed_at")
    )

    contact_view_records = (
        contact_views.select_related("viewer")
        .order_by("-viewed_at")
    )

    if not is_premium:
        profile_view_records = profile_view_records[:3]
        contact_view_records = contact_view_records[:3]

    connection_requests = ConnectionRequest.objects.filter(
        Q(sender=user) | Q(recipient=user)
    )

    accepted_connections = connection_requests.filter(
        status=ConnectionRequest.Status.ACCEPTED
    ).count()

    pending_connections = connection_requests.filter(
        recipient=user,
        status=ConnectionRequest.Status.PENDING,
    ).count()

    my_posts = FeedPost.objects.filter(
        author=user
    )

    my_post_count = my_posts.count()

    # Profile completeness based on actual populated fields.
    profile_fields = [
        profile.headline,
        profile.about,
        profile.location,
        profile.industry,
        profile.profile_photo,
        profile.linkedin_url,
        profile.github_url,
        profile.portfolio_url,
    ]

    completed_fields = sum(
        1 for field in profile_fields if field
    )

    profile_completion = round(
        completed_fields / len(profile_fields) * 100
    )

    my_applications = JobApplication.objects.filter(
        applicant=user
    )

    application_status_labels = [
        "Submitted",
        "In review",
        "Shortlisted",
        "Interview",
        "Offered",
        "Rejected",
    ]

    application_status_values = [
        my_applications.filter(
            status=status
        ).count()
        for status in [
            JobApplication.Status.SUBMITTED,
            JobApplication.Status.IN_REVIEW,
            JobApplication.Status.SHORTLISTED,
            JobApplication.Status.INTERVIEW,
            JobApplication.Status.OFFERED,
            JobApplication.Status.REJECTED,
        ]
    ]

    view_labels, view_values = monthly_counts(
        profile_views,
        "viewed_at",
    )

    contact_labels, contact_values = monthly_counts(
        contact_views,
        "viewed_at",
    )

    context.update({
        "is_premium": is_premium,
        "analytics_locked": not is_premium,

        "profile_views_total": profile_view_count,
        "contact_views_total": contact_view_count,

        "profile_view_records": profile_view_records,
        "contact_view_records": contact_view_records,

        "profile_completion": profile_completion,
        "accepted_connections": accepted_connections,
        "pending_connections": pending_connections,
        "my_post_count": my_post_count,

        "professional_kpis": [
            {
                "label": "Profile views",
                "value": profile_view_count,
            },
            {
                "label": "Contact views",
                "value": contact_view_count,
            },
            {
                "label": "Connections",
                "value": accepted_connections,
            },
            {
                "label": "Profile completion",
                "value": f"{profile_completion}%",
            },
            {
                "label": "Posts published",
                "value": my_post_count,
            },
        ],

        "view_chart_labels": json_data(view_labels),
        "view_chart_values": json_data(view_values),

        "contact_chart_labels": json_data(contact_labels),
        "contact_chart_values": json_data(contact_values),

        "application_status_labels": json_data(
            application_status_labels
        ),
        "application_status_values": json_data(
            application_status_values
        ),

        "my_application_count": my_applications.count(),
        "my_shortlisted_count": my_applications.filter(
            status=JobApplication.Status.SHORTLISTED
        ).count(),
        "my_interview_count": my_applications.filter(
            status=JobApplication.Status.INTERVIEW
        ).count(),
    })

    # --------------------------------------------------------
    # PROFESSIONAL — NO ADDITIONAL ROLE ANALYTICS
    # --------------------------------------------------------

    if role == User.Role.PROFESSIONAL:

        context["analytics_sections"] = [
            "professional",
        ]

    # --------------------------------------------------------
    # RECRUITER — PROFESSIONAL + RECRUITER ANALYTICS
    # --------------------------------------------------------

    elif role == User.Role.RECRUITER:

        # Companies created by this recruiter or managed
        # through an active company membership.
        recruiter_companies = Company.objects.filter(
            Q(created_by=user)
            | Q(
                memberships__user=user,
                memberships__is_active=True,
            )
        ).distinct()

        recruiter_jobs = JobPosting.objects.filter(
            Q(posted_by=user)
            | Q(company__in=recruiter_companies)
        ).distinct()

        recruiter_applications = JobApplication.objects.filter(
            job__in=recruiter_jobs
        )

        job_status_labels = [
            "Draft",
            "Published",
            "Closed",
        ]

        job_status_values = [
            recruiter_jobs.filter(
                status=status
            ).count()
            for status in [
                JobPosting.Status.DRAFT,
                JobPosting.Status.PUBLISHED,
                JobPosting.Status.CLOSED,
            ]
        ]

        hiring_status_labels = [
            "Submitted",
            "In review",
            "Shortlisted",
            "Interview",
            "Offered",
            "Rejected",
        ]

        hiring_status_values = [
            recruiter_applications.filter(
                status=status
            ).count()
            for status in [
                JobApplication.Status.SUBMITTED,
                JobApplication.Status.IN_REVIEW,
                JobApplication.Status.SHORTLISTED,
                JobApplication.Status.INTERVIEW,
                JobApplication.Status.OFFERED,
                JobApplication.Status.REJECTED,
            ]
        ]

        recruiter_application_labels, recruiter_application_values = (
            monthly_counts(
                recruiter_applications,
                "applied_at",
            )
        )

        context.update({
            "analytics_sections": [
                "professional",
                "recruiter",
            ],

            "recruiter_kpis": [
                {
                    "label": "Companies managed",
                    "value": recruiter_companies.count(),
                },
                {
                    "label": "Total jobs",
                    "value": recruiter_jobs.count(),
                },
                {
                    "label": "Active jobs",
                    "value": recruiter_jobs.filter(
                        status=JobPosting.Status.PUBLISHED
                    ).count(),
                },
                {
                    "label": "Applications received",
                    "value": recruiter_applications.count(),
                },
                {
                    "label": "Shortlisted candidates",
                    "value": recruiter_applications.filter(
                        status=JobApplication.Status.SHORTLISTED
                    ).count(),
                },
                {
                    "label": "Interviews",
                    "value": recruiter_applications.filter(
                        status=JobApplication.Status.INTERVIEW
                    ).count(),
                },
            ],

            "job_status_labels": json_data(job_status_labels),
            "job_status_values": json_data(job_status_values),

            "hiring_status_labels": json_data(
                hiring_status_labels
            ),
            "hiring_status_values": json_data(
                hiring_status_values
            ),

            "recruiter_trend_labels": json_data(
                recruiter_application_labels
            ),
            "recruiter_trend_values": json_data(
                recruiter_application_values
            ),

            "recent_recruiter_applications": (
                recruiter_applications
                .select_related(
                    "applicant",
                    "job",
                    "job__company",
                )
                .order_by("-applied_at")[:10]
            ),

            "top_recruiter_jobs": (
                recruiter_jobs
                .annotate(
                    application_count=Count("applications")
                )
                .order_by("-application_count")[:8]
            ),
        })

    # --------------------------------------------------------
    # TRAINER — PROFESSIONAL + TRAINER ANALYTICS
    # --------------------------------------------------------

    elif role == User.Role.TRAINER:

        trainer_courses = Course.objects.filter(
            trainer=user
        )

        trainer_enrollments = CourseEnrollment.objects.filter(
            course__in=trainer_courses
        )

        active_enrollments = trainer_enrollments.filter(
            status=CourseEnrollment.Status.ACTIVE
        )

        completed_enrollments = trainer_enrollments.filter(
            status=CourseEnrollment.Status.COMPLETED
        )

        paid_course_payments = CoursePayment.objects.filter(
            course__in=trainer_courses,
            status=CoursePayment.Status.PAID,
        )

        course_revenue = (
            paid_course_payments.aggregate(
                total=Sum("amount")
            )["total"] or 0
        )

        course_labels = list(
            trainer_courses.values_list(
                "title",
                flat=True,
            )[:10]
        )

        course_enrollment_values = [
            trainer_enrollments.filter(
                course=course
            ).count()
            for course in trainer_courses[:10]
        ]

        course_completion_values = [
            trainer_enrollments.filter(
                course=course,
                status=CourseEnrollment.Status.COMPLETED,
            ).count()
            for course in trainer_courses[:10]
        ]

        trainer_enrollment_labels, trainer_enrollment_values = (
            monthly_counts(
                trainer_enrollments,
                "enrolled_at",
            )
        )

        lesson_progress_count = CourseLessonProgress.objects.filter(
            enrollment__course__in=trainer_courses,
            is_completed=True,
        ).count()

        total_lessons = CourseLessonProgress.objects.filter(
            enrollment__course__in=trainer_courses
        ).count()

        lesson_completion_rate = (
            round(
                lesson_progress_count / total_lessons * 100
            )
            if total_lessons else 0
        )

        context.update({
            "analytics_sections": [
                "professional",
                "trainer",
            ],

            "trainer_kpis": [
                {
                    "label": "Total courses",
                    "value": trainer_courses.count(),
                },
                {
                    "label": "Published courses",
                    "value": trainer_courses.filter(
                        is_published=True
                    ).count(),
                },
                {
                    "label": "Total learners",
                    "value": trainer_enrollments.values(
                        "learner"
                    ).distinct().count(),
                },
                {
                    "label": "Active enrollments",
                    "value": active_enrollments.count(),
                },
                {
                    "label": "Completed enrollments",
                    "value": completed_enrollments.count(),
                },
                {
                    "label": "Course revenue",
                    "value": f"₹{course_revenue:,.2f}",
                },
                {
                    "label": "Lesson completion",
                    "value": f"{lesson_completion_rate}%",
                },
            ],

            "course_chart_labels": json_data(course_labels),
            "course_enrollment_values": json_data(
                course_enrollment_values
            ),
            "course_completion_values": json_data(
                course_completion_values
            ),

            "trainer_trend_labels": json_data(
                trainer_enrollment_labels
            ),
            "trainer_trend_values": json_data(
                trainer_enrollment_values
            ),

            "top_trainer_courses": (
                trainer_courses
                .annotate(
                    enrollment_count=Count("enrollments")
                )
                .order_by("-enrollment_count")[:10]
            ),

            "recent_enrollments": (
                trainer_enrollments
                .select_related("learner", "course")
                .order_by("-enrolled_at")[:10]
            ),
        })

    return render(
        request,
        "core/analytics/dashboard.html",
        context,
    )

import json

from django.http import HttpResponse, HttpResponseForbidden
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST

from .models import Resume
from .forms import ResumeForm
from .services import (
    is_professional_premium,
    calculate_profile_completion,
    get_resume_prefill_data,
)


# ============================================================
# PREMIUM RESUME BUILDER
# Shared by Professional, Recruiter and Trainer
# ============================================================

RESUME_ALLOWED_ROLES = {
    User.Role.PROFESSIONAL,
    User.Role.RECRUITER,
    User.Role.TRAINER,
}


def resume_access_required(view_func):
    """
    Allows only Professional, Recruiter and Trainer accounts
    with an active shared Professional Premium subscription.
    """

    from functools import wraps

    @wraps(view_func)
    @login_required
    def wrapper(request, *args, **kwargs):

        if request.user.role not in RESUME_ALLOWED_ROLES:
            return HttpResponseForbidden(
                "Resume Builder is not available for this account."
            )

        if not is_professional_premium(request.user):
            messages.warning(
                request,
                "Resume Builder is a Premium feature. Upgrade to access it."
            )
            return redirect("core:premium_plans")

        return view_func(request, *args, **kwargs)

    return wrapper


def _resume_content_from_request(request):
    raw = request.POST.get("content_json", "{}")

    if len(raw) > 100000:
        raise ValueError("Resume content is too large.")

    try:
        content = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise ValueError("Invalid resume section data.")

    if not isinstance(content, dict):
        raise ValueError("Resume sections must be an object.")

    allowed = {
        "skills",
        "experience",
        "education",
        "projects",
        "certifications",
        "languages",
        "achievements",
    }

    content = {
        key: value
        for key, value in content.items()
        if key in allowed
    }

    for key, value in content.items():
        if not isinstance(value, list):
            raise ValueError(f"{key.title()} must be a list.")

        if len(value) > 50:
            raise ValueError(f"Too many entries in {key}.")

        for item in value:
            if not isinstance(item, dict):
                raise ValueError(f"Invalid entry in {key}.")

            for field, field_value in item.items():
                if not isinstance(field_value, (str, int, float, bool, type(None))):
                    raise ValueError("Invalid field value.")

                if isinstance(field_value, str) and len(field_value) > 5000:
                    raise ValueError("A resume field is too long.")

    return content


def _resume_form_context(request, form, resume=None):
    if resume:
        content = resume.content or {}
    else:
        content = get_resume_prefill_data(request.user)

    return {
        "form": form,
        "resume": resume,
        "content_json": json.dumps(content),
        "is_edit": bool(resume),
    }


@resume_access_required
def resume_list(request):
    resumes = Resume.objects.filter(
        user=request.user
    )

    return render(
        request,
        "core/resumes/list.html",
        {
            "resumes": resumes,
            "is_premium": True,
        },
    )


@resume_access_required
def resume_create(request):

    initial = {
        "full_name": request.user.get_full_name(),
        "email": request.user.email,
        "phone": request.user.phone or "",
    }

    if request.method == "POST":
        form = ResumeForm(request.POST)

        if form.is_valid():
            try:
                content = _resume_content_from_request(request)
            except ValueError as exc:
                messages.error(request, str(exc))
                return render(
                    request,
                    "core/resumes/editor.html",
                    _resume_form_context(request, form),
                )

            resume = form.save(commit=False)
            resume.user = request.user
            resume.content = content
            resume.save()

            messages.success(request, "Resume created successfully.")
            return redirect("core:resume_edit", pk=resume.pk)

    else:
        initial.update(get_resume_prefill_data(request.user))
        form = ResumeForm(initial=initial)

    return render(
        request,
        "core/resumes/editor.html",
        _resume_form_context(request, form),
    )


@resume_access_required
def resume_edit(request, pk):

    resume = get_object_or_404(
        Resume,
        pk=pk,
        user=request.user,
    )

    if request.method == "POST":
        form = ResumeForm(request.POST, instance=resume)

        if form.is_valid():
            try:
                content = _resume_content_from_request(request)
            except ValueError as exc:
                messages.error(request, str(exc))
                return render(
                    request,
                    "core/resumes/editor.html",
                    _resume_form_context(request, form, resume),
                )

            updated = form.save(commit=False)
            updated.content = content
            updated.save()

            messages.success(request, "Resume updated successfully.")
            return redirect("core:resume_preview", pk=resume.pk)

    else:
        form = ResumeForm(instance=resume)

    return render(
        request,
        "core/resumes/editor.html",
        _resume_form_context(request, form, resume),
    )


@resume_access_required
def resume_preview(request, pk):

    resume = get_object_or_404(
        Resume,
        pk=pk,
        user=request.user,
    )

    return render(
        request,
        "core/resumes/preview.html",
        {"resume": resume},
    )


from io import BytesIO
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.contrib import messages

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    HRFlowable,
    KeepTogether,
)
@resume_access_required
def resume_download(request, pk):

    resume = get_object_or_404(
        Resume,
        pk=pk,
        user=request.user,
    )

    from io import BytesIO
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        SimpleDocTemplate,
        Paragraph,
        Spacer,
        HRFlowable,
        KeepTogether,
    )

    try:
        buffer = BytesIO()

        # -----------------------------------------
        # COLORS
        # -----------------------------------------

        try:
            accent = colors.HexColor(
                resume.accent_color or "#123B78"
            )
        except (ValueError, TypeError):
            accent = colors.HexColor("#123B78")

        dark = colors.HexColor("#273047")
        muted = colors.HexColor("#778197")
        border = colors.HexColor("#DFE3EB")

        # -----------------------------------------
        # DOCUMENT
        # -----------------------------------------

        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=17 * mm,
            leftMargin=17 * mm,
            topMargin=16 * mm,
            bottomMargin=16 * mm,
            title=resume.title or "Resume",
        )

        styles = getSampleStyleSheet()

        name_style = ParagraphStyle(
            "ResumeName",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=25,
            leading=30,
            textColor=colors.HexColor("#20283C"),
            spaceAfter=3,
        )

        headline_style = ParagraphStyle(
            "ResumeHeadline",
            parent=styles["Normal"],
            fontSize=12,
            leading=16,
            textColor=accent,
            spaceAfter=7,
        )

        contact_style = ParagraphStyle(
            "ResumeContact",
            parent=styles["Normal"],
            fontSize=8.5,
            leading=12,
            textColor=muted,
            spaceAfter=2,
        )

        section_style = ParagraphStyle(
            "ResumeSection",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=accent,
            spaceBefore=14,
            spaceAfter=5,
            keepWithNext=True,
        )

        body_style = ParagraphStyle(
            "ResumeBody",
            parent=styles["Normal"],
            fontSize=9,
            leading=13,
            textColor=dark,
            spaceAfter=4,
        )

        item_title_style = ParagraphStyle(
            "ResumeItemTitle",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=13,
            textColor=dark,
        )

        muted_style = ParagraphStyle(
            "ResumeMuted",
            parent=styles["Normal"],
            fontSize=8.5,
            leading=12,
            textColor=muted,
        )

        skill_style = ParagraphStyle(
            "ResumeSkills",
            parent=styles["Normal"],
            fontSize=8.5,
            leading=13,
            textColor=dark,
        )

        # -----------------------------------------
        # HELPERS
        # -----------------------------------------

        def safe(value):
            if value is None:
                return ""

            return escape(str(value)).replace(
                "\n", "<br/>"
            )

        def add_section(title):
            story.append(
                Paragraph(
                    safe(title.upper()),
                    section_style,
                )
            )

            story.append(
                HRFlowable(
                    width="100%",
                    thickness=0.7,
                    color=border,
                    spaceAfter=7,
                )
            )

        def add_paragraph(value, style=body_style):
            if value:
                story.append(
                    Paragraph(
                        safe(value),
                        style,
                    )
                )

        def add_item(title, details=None, description=None):

            elements = []

            if title:
                elements.append(
                    Paragraph(
                        safe(title),
                        item_title_style,
                    )
                )

            if details:
                elements.append(
                    Paragraph(
                        safe(details),
                        muted_style,
                    )
                )

            if description:
                elements.append(
                    Spacer(1, 3)
                )

                elements.append(
                    Paragraph(
                        safe(description),
                        body_style,
                    )
                )

            elements.append(
                Spacer(1, 9)
            )

            story.append(
                KeepTogether(elements)
            )

        def join_values(*values):
            return " | ".join(
                str(value)
                for value in values
                if value not in (None, "")
            )

        def get_content_list(key):
            value = content.get(key, [])
            return value if isinstance(value, list) else []

        # -----------------------------------------
        # RESUME CONTENT
        # -----------------------------------------

        story = []

        content = resume.content or {}

        if not isinstance(content, dict):
            content = {}

        # -----------------------------------------
        # HEADER
        # -----------------------------------------

        full_name = (
            resume.full_name
            or resume.user.username
        )

        story.append(
            Paragraph(
                safe(full_name),
                name_style,
            )
        )

        if resume.headline:
            story.append(
                Paragraph(
                    safe(resume.headline),
                    headline_style,
                )
            )

        contact = join_values(
            resume.email,
            resume.phone,
            resume.location,
        )

        if contact:
            add_paragraph(
                contact,
                contact_style,
            )

        links = join_values(
            resume.linkedin_url,
            resume.github_url,
            resume.portfolio_url,
            resume.website,
        )

        if links:
            add_paragraph(
                links,
                contact_style,
            )

        story.append(Spacer(1, 10))

        story.append(
            HRFlowable(
                width="100%",
                thickness=2,
                color=accent,
                spaceAfter=8,
            )
        )

        # -----------------------------------------
        # PROFESSIONAL SUMMARY
        # -----------------------------------------

        if resume.professional_summary:
            add_section("Professional Summary")

            add_paragraph(
                resume.professional_summary
            )

        # -----------------------------------------
        # SKILLS
        # -----------------------------------------

        skills = get_content_list("skills")

        skill_names = []

        for skill in skills:
            if isinstance(skill, dict):
                name = skill.get("name", "")
            else:
                name = skill

            if name:
                skill_names.append(str(name))

        if skill_names:
            add_section("Skills")

            add_paragraph(
                "  •  ".join(skill_names),
                skill_style,
            )

        # -----------------------------------------
        # WORK EXPERIENCE
        # -----------------------------------------

        experiences = get_content_list("experience")

        if experiences:
            add_section("Work Experience")

            for item in experiences:

                if not isinstance(item, dict):
                    continue

                title = item.get("title", "")

                company = item.get("company", "")

                start_date = item.get("start_date", "")

                if item.get("is_current"):
                    end_date = "Present"
                else:
                    end_date = item.get("end_date", "")

                date = join_values(
                    start_date,
                    end_date,
                )

                details = join_values(
                    company,
                    item.get("location", ""),
                    date,
                )

                add_item(
                    title=title,
                    details=details,
                    description=item.get("description", ""),
                )

        # -----------------------------------------
        # EDUCATION
        # -----------------------------------------

        education_list = get_content_list("education")

        if education_list:
            add_section("Education")

            for item in education_list:

                if not isinstance(item, dict):
                    continue

                title = item.get("qualification", "")

                details = join_values(
                    item.get("institution", ""),
                    item.get("field_of_study", ""),
                )

                date_grade = join_values(
                    join_values(
                        item.get("start_date", ""),
                        item.get("end_date", ""),
                    ),
                    item.get("grade", ""),
                )

                add_item(
                    title=title,
                    details=details,
                    description=date_grade,
                )

        # -----------------------------------------
        # PROJECTS
        # -----------------------------------------

        projects = get_content_list("projects")

        if projects:
            add_section("Projects")

            for item in projects:

                if not isinstance(item, dict):
                    continue

                add_item(
                    title=item.get("name", ""),
                    details=item.get("technologies", ""),
                    description=join_values(
                        item.get("description", ""),
                        item.get("url", ""),
                    ),
                )

        # -----------------------------------------
        # CERTIFICATIONS
        # -----------------------------------------

        certifications = get_content_list("certifications")

        if certifications:
            add_section("Certifications")

            for item in certifications:

                if not isinstance(item, dict):
                    continue

                add_item(
                    title=item.get("name", ""),
                    details=join_values(
                        item.get("organization", ""),
                        item.get("issue_date", ""),
                    ),
                    description=item.get("credential_url", ""),
                )

        # -----------------------------------------
        # ACHIEVEMENTS
        # -----------------------------------------

        achievements = get_content_list("achievements")

        if achievements:
            add_section("Achievements")

            for item in achievements:

                if isinstance(item, dict):
                    description = item.get("description", "")
                else:
                    description = item

                if description:
                    add_paragraph(
                        "• " + str(description)
                    )

        # -----------------------------------------
        # LANGUAGES
        # -----------------------------------------

        languages = get_content_list("languages")

        if languages:
            add_section("Languages")

            for item in languages:

                if not isinstance(item, dict):
                    continue

                add_paragraph(
                    join_values(
                        item.get("name", ""),
                        item.get("proficiency", ""),
                    )
                )

        # -----------------------------------------
        # GENERATE PDF
        # -----------------------------------------

        doc.build(story)

        pdf_file = buffer.getvalue()
        buffer.close()

        safe_title = "".join(
            character
            for character in (resume.title or "resume")
            if character.isalnum()
            or character in ("-", "_")
        ).strip() or "resume"

        response = HttpResponse(
            pdf_file,
            content_type="application/pdf",
        )

        response["Content-Disposition"] = (
            f'attachment; filename="{safe_title}.pdf"'
        )

        return response

    except Exception:
        import logging

        logger = logging.getLogger(__name__)
        logger.exception("Resume PDF generation failed")

        messages.error(
            request,
            "Unable to generate your resume PDF. Please try again."
        )

        return redirect(
            "core:resume_preview",
            pk=resume.pk,
        )
        
@resume_access_required
@require_POST
def resume_duplicate(request, pk):

    original = get_object_or_404(
        Resume,
        pk=pk,
        user=request.user,
    )

    duplicate = Resume.objects.create(
        user=request.user,
        title=f"{original.title} (Copy)",
        template=original.template,
        full_name=original.full_name,
        email=original.email,
        phone=original.phone,
        location=original.location,
        headline=original.headline,
        professional_summary=original.professional_summary,
        linkedin_url=original.linkedin_url,
        github_url=original.github_url,
        portfolio_url=original.portfolio_url,
        website=original.website,
        content=original.content,
        accent_color=original.accent_color,
        is_default=False,
    )

    messages.success(request, "Resume duplicated successfully.")
    return redirect("core:resume_edit", pk=duplicate.pk)


@resume_access_required
@require_POST
def resume_set_default(request, pk):

    resume = get_object_or_404(
        Resume,
        pk=pk,
        user=request.user,
    )

    with transaction.atomic():
        Resume.objects.filter(
            user=request.user,
            is_default=True,
        ).update(is_default=False)

        Resume.objects.filter(
            pk=resume.pk,
            user=request.user,
        ).update(is_default=True)

    messages.success(request, "Default resume updated.")
    return redirect("core:resume_list")


@resume_access_required
@require_POST
def resume_delete(request, pk):

    resume = get_object_or_404(
        Resume,
        pk=pk,
        user=request.user,
    )

    was_default = resume.is_default
    resume.delete()

    if was_default:
        next_resume = Resume.objects.filter(
            user=request.user
        ).order_by("-updated_at").first()

        if next_resume:
            next_resume.is_default = True
            next_resume.save(update_fields=["is_default"])

    messages.success(request, "Resume deleted successfully.")
    return redirect("core:resume_list")

from django.core.paginator import Paginator
from django.db.models import Count, Sum, Q
from django.db import transaction
from django.utils import timezone

from .models import (
    User,
    Company,
    JobPosting,
    JobApplication,
    Course,
    CourseEnrollment,
    PaymentTransaction,
    ProfessionalPremiumPlan,
    ProfessionalPremiumSubscription,
    ProfessionalPremiumPayment,
    CompanySubscription,
    JobPlan,
    CoursePayment,
    PlatformAuditLog,
)

from .forms import (
    PlatformUserFilterForm,
    JobPlanAdminForm,
    PremiumPlanAdminForm,
)


# ============================================================
# RBITEZONE PLATFORM ADMINISTRATION
# ============================================================

def platform_admin_required(view_func):
    from functools import wraps

    @wraps(view_func)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_platform_admin(request.user):
            return HttpResponseForbidden(
                "Platform administrator access required."
            )
        return view_func(request, *args, **kwargs)

    return wrapper


def _platform_audit(request, action, target=None, description="", metadata=None):
    PlatformAuditLog.objects.create(
        actor=request.user,
        action=action,
        target_type=target.__class__.__name__ if target else "",
        target_id=str(target.pk) if target else "",
        description=description,
        metadata=metadata or {},
        ip_address=(
            request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
            or request.META.get("REMOTE_ADDR")
        ),
    )


@platform_admin_required
def platform_admin_dashboard(request):
    now = timezone.now()
    month_start = now.replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )

    context = {
        "total_users": User.objects.count(),
        "professionals": User.objects.filter(
            role=User.Role.PROFESSIONAL
        ).count(),
        "recruiters": User.objects.filter(
            role=User.Role.RECRUITER
        ).count(),
        "trainers": User.objects.filter(
            role=User.Role.TRAINER
        ).count(),
        "active_users": User.objects.filter(is_active=True).count(),
        "pending_approval": User.objects.filter(
            is_approved=False,
            is_active=True,
        ).exclude(role=User.Role.SUPERUSER).count(),

        "total_companies": Company.objects.count(),
        "unverified_companies": Company.objects.filter(
            is_verified=False
        ).count(),

        "total_jobs": JobPosting.objects.count(),
        "published_jobs": JobPosting.objects.filter(
            status=JobPosting.Status.PUBLISHED
        ).count(),
        "draft_jobs": JobPosting.objects.filter(
            status=JobPosting.Status.DRAFT
        ).count(),
        "closed_jobs": JobPosting.objects.filter(
            status=JobPosting.Status.CLOSED
        ).count(),
        "total_applications": JobApplication.objects.count(),

        "total_courses": Course.objects.count(),
        "published_courses": Course.objects.filter(
            is_published=True
        ).count(),
        "unpublished_courses": Course.objects.filter(
            is_published=False
        ).count(),
        "total_enrollments": CourseEnrollment.objects.count(),

        "company_revenue": PaymentTransaction.objects.filter(
            status=PaymentTransaction.Status.PAID
        ).aggregate(total=Sum("amount"))["total"] or 0,

        "premium_revenue": ProfessionalPremiumPayment.objects.filter(
            status=ProfessionalPremiumPayment.Status.PAID
        ).aggregate(total=Sum("amount"))["total"] or 0,

        "course_revenue": CoursePayment.objects.filter(
            status=CoursePayment.Status.PAID
        ).aggregate(total=Sum("amount"))["total"] or 0,

        "monthly_registrations": User.objects.filter(
            created_at__gte=month_start
        ).count(),

        "recent_users": User.objects.order_by(
            "-created_at"
        )[:8],

        "recent_jobs": JobPosting.objects.select_related(
            "company", "posted_by"
        ).order_by("-created_at")[:8],

        "recent_audit_logs": PlatformAuditLog.objects.select_related(
            "actor"
        )[:10],
    }

    context["total_revenue"] = (
        context["company_revenue"]
        + context["premium_revenue"]
        + context["course_revenue"]
    )

    return render(
        request,
        "core/superuser/dashboard.html",
        context,
    )


# ============================================================
# USER MANAGEMENT
# ============================================================

@platform_admin_required
def platform_users(request):
    form = PlatformUserFilterForm(request.GET or None)

    users = User.objects.all().order_by("-created_at")

    if form.is_valid():
        query = form.cleaned_data.get("q")
        role = form.cleaned_data.get("role")
        status = form.cleaned_data.get("status")

        if query:
            users = users.filter(
                Q(username__icontains=query)
                | Q(email__icontains=query)
                | Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
                | Q(phone__icontains=query)
            )

        if role:
            users = users.filter(role=role)

        if status == "active":
            users = users.filter(is_active=True)
        elif status == "inactive":
            users = users.filter(is_active=False)
        elif status == "unapproved":
            users = users.filter(is_approved=False)

    page = Paginator(users, 25).get_page(request.GET.get("page"))

    return render(
        request,
        "core/superuser/users.html",
        {
            "form": form,
            "users": page,
            "page_obj": page,
        },
    )


@platform_admin_required
@require_POST
def platform_user_action(request, user_id):
    target = get_object_or_404(User, pk=user_id)

    if target.pk == request.user.pk:
        messages.error(request, "You cannot change your own account here.")
        return redirect("core:platform_users")

    if target.is_superuser or target.role == User.Role.SUPERUSER:
        messages.error(
            request,
            "Superuser accounts cannot be suspended or changed here."
        )
        return redirect("core:platform_users")

    action = request.POST.get("action")

    if action == "approve":
        target.is_approved = True
        target.save(update_fields=["is_approved"])
        audit_action = "USER_APPROVED"
        description = f"Approved user {target.username}."

    elif action == "suspend":
        target.is_active = False
        target.save(update_fields=["is_active"])
        audit_action = "USER_SUSPENDED"
        description = f"Suspended user {target.username}."

    elif action == "reactivate":
        target.is_active = True
        target.save(update_fields=["is_active"])
        audit_action = "USER_REACTIVATED"
        description = f"Reactivated user {target.username}."

    else:
        messages.error(request, "Invalid user action.")
        return redirect("core:platform_users")

    _platform_audit(
        request,
        audit_action,
        target,
        description,
    )

    messages.success(request, description)
    return redirect("core:platform_users")


# ============================================================
# JOB MODERATION
# ============================================================

@platform_admin_required
def platform_jobs(request):
    jobs = JobPosting.objects.select_related(
        "company", "posted_by"
    ).order_by("-created_at")

    status = request.GET.get("status", "")
    query = request.GET.get("q", "").strip()

    if status in dict(JobPosting.Status.choices):
        jobs = jobs.filter(status=status)

    if query:
        jobs = jobs.filter(
            Q(title__icontains=query)
            | Q(company__name__icontains=query)
            | Q(posted_by__username__icontains=query)
        )

    page = Paginator(jobs, 25).get_page(request.GET.get("page"))

    return render(
        request,
        "core/superuser/jobs.html",
        {
            "jobs": page,
            "page_obj": page,
            "selected_status": status,
            "query": query,
            "status_choices": JobPosting.Status.choices,
        },
    )


@platform_admin_required
@require_POST
def platform_job_action(request, job_id):
    job = get_object_or_404(
        JobPosting.objects.select_related("company"),
        pk=job_id,
    )

    action = request.POST.get("action")

    if action == "publish":
        job.status = JobPosting.Status.PUBLISHED
        if not job.published_at:
            job.published_at = timezone.now()
        description = f"Published job {job.title}."

    elif action == "unpublish":
        job.status = JobPosting.Status.DRAFT
        description = f"Unpublished job {job.title}."

    elif action == "close":
        job.status = JobPosting.Status.CLOSED
        description = f"Closed job {job.title}."

    else:
        messages.error(request, "Invalid job moderation action.")
        return redirect("core:platform_jobs")

    job.save(update_fields=["status", "published_at", "updated_at"])

    _platform_audit(
        request,
        f"JOB_{action.upper()}",
        job,
        description,
    )

    messages.success(request, description)
    return redirect("core:platform_jobs")


# ============================================================
# COURSE MODERATION
# ============================================================

@platform_admin_required
def platform_courses(request):
    courses = Course.objects.select_related(
        "trainer"
    ).annotate(
        enrollment_count=Count("enrollments")
    ).order_by("-created_at")

    query = request.GET.get("q", "").strip()
    published = request.GET.get("published", "")

    if query:
        courses = courses.filter(
            Q(title__icontains=query)
            | Q(category__icontains=query)
            | Q(trainer__username__icontains=query)
        )

    if published == "yes":
        courses = courses.filter(is_published=True)
    elif published == "no":
        courses = courses.filter(is_published=False)

    page = Paginator(courses, 25).get_page(request.GET.get("page"))

    return render(
        request,
        "core/superuser/courses.html",
        {
            "courses": page,
            "page_obj": page,
            "query": query,
            "published": published,
        },
    )


@platform_admin_required
@require_POST
def platform_course_action(request, course_id):
    course = get_object_or_404(Course, pk=course_id)
    action = request.POST.get("action")

    if action == "publish":
        course.is_published = True
        description = f"Published course {course.title}."

    elif action == "unpublish":
        course.is_published = False
        description = f"Unpublished course {course.title}."

    elif action == "suspend_premium":
        course.premium_suspended = True
        description = f"Suspended Premium access for {course.title}."

    elif action == "restore_premium":
        course.premium_suspended = False
        description = f"Restored Premium access for {course.title}."

    else:
        messages.error(request, "Invalid course action.")
        return redirect("core:platform_courses")

    course.save()

    _platform_audit(
        request,
        f"COURSE_{action.upper()}",
        course,
        description,
    )

    messages.success(request, description)
    return redirect("core:platform_courses")


# ============================================================
# PAYMENT MONITORING — READ ONLY
# ============================================================

@platform_admin_required
def platform_payments(request):
    company_payments = PaymentTransaction.objects.select_related(
        "company", "plan", "initiated_by"
    ).order_by("-created_at")

    premium_payments = ProfessionalPremiumPayment.objects.select_related(
        "user", "plan", "subscription"
    ).order_by("-created_at")

    course_payments = CoursePayment.objects.select_related(
        "learner", "course"
    ).order_by("-created_at")

    status = request.GET.get("status", "").strip()

    if status:
        company_payments = company_payments.filter(status=status)
        premium_payments = premium_payments.filter(status=status)
        course_payments = course_payments.filter(status=status)

    context = {
        "company_payments": company_payments[:100],
        "premium_payments": premium_payments[:100],
        "course_payments": course_payments[:100],
        "company_revenue": PaymentTransaction.objects.filter(
            status=PaymentTransaction.Status.PAID
        ).aggregate(total=Sum("amount"))["total"] or 0,
        "premium_revenue": ProfessionalPremiumPayment.objects.filter(
            status=ProfessionalPremiumPayment.Status.PAID
        ).aggregate(total=Sum("amount"))["total"] or 0,
        "course_revenue": CoursePayment.objects.filter(
            status=CoursePayment.Status.PAID
        ).aggregate(total=Sum("amount"))["total"] or 0,
        "selected_status": status,
    }

    return render(
        request,
        "core/superuser/payments.html",
        context,
    )


# ============================================================
# SUBSCRIPTION MANAGEMENT
# ============================================================

@platform_admin_required
def platform_subscriptions(request):
    context = {
        "professional_subscriptions":
            ProfessionalPremiumSubscription.objects.select_related(
                "user", "plan"
            ).order_by("-created_at")[:100],

        "company_subscriptions":
            CompanySubscription.objects.select_related(
                "company", "plan"
            ).order_by("-created_at")[:100],
    }

    return render(
        request,
        "core/superuser/subscriptions.html",
        context,
    )


# ============================================================
# PLAN MANAGEMENT
# ============================================================

@platform_admin_required
def platform_plans(request):
    return render(
        request,
        "core/superuser/plans.html",
        {
            "job_plans": JobPlan.objects.all(),
            "premium_plans": ProfessionalPremiumPlan.objects.all(),
        },
    )


@platform_admin_required
def platform_job_plan_edit(request, plan_id=None):
    instance = (
        get_object_or_404(JobPlan, pk=plan_id)
        if plan_id else None
    )

    form = JobPlanAdminForm(
        request.POST or None,
        instance=instance,
    )

    if request.method == "POST" and form.is_valid():
        plan = form.save()
        _platform_audit(
            request,
            "JOB_PLAN_SAVED",
            plan,
            f"Saved recruiter plan {plan.name}.",
        )
        messages.success(request, "Recruiter plan saved.")
        return redirect("core:platform_plans")

    return render(
        request,
        "core/superuser/plan_form.html",
        {"form": form, "heading": "Recruiter Job Plan"},
    )


@platform_admin_required
def platform_premium_plan_edit(request, plan_id=None):
    instance = (
        get_object_or_404(ProfessionalPremiumPlan, pk=plan_id)
        if plan_id else None
    )

    form = PremiumPlanAdminForm(
        request.POST or None,
        instance=instance,
    )

    if request.method == "POST" and form.is_valid():
        plan = form.save()
        _platform_audit(
            request,
            "PREMIUM_PLAN_SAVED",
            plan,
            f"Saved Professional Premium plan {plan.name}.",
        )
        messages.success(request, "Professional Premium plan saved.")
        return redirect("core:platform_plans")

    return render(
        request,
        "core/superuser/plan_form.html",
        {"form": form, "heading": "Professional Premium Plan"},
    )


# ============================================================
# AUDIT LOGS
# ============================================================

@platform_admin_required
def platform_audit_logs(request):
    logs = PlatformAuditLog.objects.select_related(
        "actor"
    ).all()

    query = request.GET.get("q", "").strip()

    if query:
        logs = logs.filter(
            Q(action__icontains=query)
            | Q(description__icontains=query)
            | Q(target_type__icontains=query)
            | Q(actor__username__icontains=query)
        )

    page = Paginator(logs, 50).get_page(request.GET.get("page"))

    return render(
        request,
        "core/superuser/audit_logs.html",
        {
            "logs": page,
            "page_obj": page,
            "query": query,
        },
    )


from django.shortcuts import render


def about(request):
    return render(request, "core/static_pages/about.html")


def contact(request):
    return render(request, "core/static_pages/contact.html")


def how_it_works(request):
    return render(request, "core/static_pages/how_it_works.html")


def privacy_policy(request):
    return render(request, "core/static_pages/privacy_policy.html")


def terms(request):
    return render(request, "core/static_pages/terms.html")


def cookie_policy(request):
    return render(request, "core/static_pages/cookie_policy.html")


def disclaimer(request):
    return render(request, "core/static_pages/disclaimer.html")


def refund_policy(request):
    return render(request, "core/static_pages/refund_policy.html")


def community_guidelines(request):
    return render(request, "core/static_pages/community_guidelines.html")
