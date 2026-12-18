
from django import forms
from django.core.exceptions import ValidationError
from captcha.fields import CaptchaField

from .models import (
    User,
    ProfessionalProfile,
    Experience,
    Education,
    Certification,
    Project,
    ProfileSkill,
    RecruiterProfile,
    TrainerProfile,
)

from django.utils import timezone
from django.utils.text import slugify

from .models import (
    Company,
    CompanyMembership,
    CompanyInvitation,
    CompanyJoinRequest,
    JobPosting,
    JobApplication,
    JobPlan,
)

# =========================================================
# REGISTRATION FORM
# =========================================================

class RegistrationForm(forms.ModelForm):
    password1 = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Create a strong password",
                "autocomplete": "new-password",
            }
        ),
        min_length=10,
    )

    password2 = forms.CharField(
        label="Confirm password",
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Confirm your password",
                "autocomplete": "new-password",
            }
        ),
    )

    captcha = CaptchaField()

    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "username",
            "email",
            "phone",
        ]

        widgets = {
            "first_name": forms.TextInput(
                attrs={"placeholder": "First name"}
            ),
            "last_name": forms.TextInput(
                attrs={"placeholder": "Last name"}
            ),
            "username": forms.TextInput(
                attrs={"placeholder": "Choose a username"}
            ),
            "email": forms.EmailInput(
                attrs={"placeholder": "Email address"}
            ),
            "phone": forms.TextInput(
                attrs={"placeholder": "Phone number"}
            ),
        }

    def __init__(self, *args, role, **kwargs):
        super().__init__(*args, **kwargs)
        self.role = role

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError(
                "This email address is already registered."
            )

        return email

    def clean_username(self):
        username = self.cleaned_data["username"].strip()

        if User.objects.filter(
            username__iexact=username
        ).exists():
            raise ValidationError(
                "This username is already taken."
            )

        return username

    def clean_phone(self):
        phone = self.cleaned_data.get("phone") or ""
        phone = phone.strip()

        if phone and User.objects.filter(phone=phone).exists():
            raise ValidationError(
                "This phone number is already registered."
            )

        return phone or None

    def clean(self):
        cleaned_data = super().clean()

        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")

        if password1 and password2 and password1 != password2:
            self.add_error(
                "password2",
                "Passwords do not match.",
            )

        return cleaned_data

    
    def save(self, commit=True):
        user = super().save(commit=False)

        user.role = self.role
        user.set_password(self.cleaned_data["password1"])
        user.is_active = False
        user.email_verified = False
        user.is_approved = False

        if not commit:
            return user

        user.save()

        # Automatically create the shared profile for every registered role.
        ProfessionalProfile.objects.get_or_create(user=user)

        # Create role-specific profiles.
        if self.role == User.Role.RECRUITER:
            RecruiterProfile.objects.get_or_create(user=user)

        elif self.role == User.Role.TRAINER:
            TrainerProfile.objects.get_or_create(user=user)

        return user



# =========================================================
# LOGIN FORM
# =========================================================

class LoginForm(forms.Form):
    identifier = forms.CharField(
        label="Email, username or phone",
        widget=forms.TextInput(
            attrs={
                "placeholder": "Email, username or phone",
                "autocomplete": "username",
            }
        ),
    )

    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Enter your password",
                "autocomplete": "current-password",
            }
        ),
    )

    captcha = CaptchaField()


# =========================================================
# EMAIL OTP FORM
# =========================================================

class OTPForm(forms.Form):
    code = forms.RegexField(
        regex=r"^\d{6}$",
        label="6-digit verification code",
        error_messages={
            "invalid": "Enter a valid 6-digit verification code."
        },
        widget=forms.TextInput(
            attrs={
                "placeholder": "Enter 6-digit OTP",
                "maxlength": "6",
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
            }
        ),
    )


# =========================================================
# SHARED LINKEDIN-STYLE PROFILE
# Used by Professional, Recruiter and Trainer
# =========================================================

class ProfessionalProfileForm(forms.ModelForm):
    class Meta:
        model = ProfessionalProfile

        exclude = [
            "user",
            "created_at",
            "updated_at",
        ]

        widgets = {
            "profile_photo": forms.ClearableFileInput(),
            "cover_photo": forms.ClearableFileInput(),

            "headline": forms.TextInput(
                attrs={
                    "placeholder": (
                        "Example: Power Platform Developer | "
                        "Power Apps | Power Automate"
                    ),
                }
            ),

            "about": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": (
                        "Introduce yourself, your experience, "
                        "skills and career goals."
                    ),
                }
            ),

            "location": forms.TextInput(
                attrs={
                    "placeholder": "City, state or country",
                }
            ),

            "industry": forms.TextInput(
                attrs={
                    "placeholder": "Your industry",
                }
            ),

            "website": forms.URLInput(
                attrs={"placeholder": "https://example.com"}
            ),

            "linkedin_url": forms.URLInput(
                attrs={
                    "placeholder": "https://linkedin.com/in/username"
                }
            ),

            "github_url": forms.URLInput(
                attrs={
                    "placeholder": "https://github.com/username"
                }
            ),

            "portfolio_url": forms.URLInput(
                attrs={
                    "placeholder": "https://yourportfolio.com"
                }
            ),

            "open_to_work": forms.CheckboxInput(),

            "profile_visibility": forms.Select(),
        }


# =========================================================
# EXPERIENCE
# =========================================================

class ExperienceForm(forms.ModelForm):
    class Meta:
        model = Experience
        exclude = ["profile"]

        widgets = {
            "title": forms.TextInput(
                attrs={"placeholder": "Job title"}
            ),

            "company": forms.TextInput(
                attrs={"placeholder": "Company name"}
            ),

            "location": forms.TextInput(
                attrs={"placeholder": "Job location"}
            ),

            "employment_type": forms.TextInput(
                attrs={
                    "placeholder": (
                        "Full-time, Part-time, Contract, Internship"
                    )
                }
            ),

            "start_date": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),

            "end_date": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),

            "description": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": (
                        "Describe your responsibilities and achievements."
                    ),
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["start_date"].input_formats = ["%Y-%m-%d"]
        self.fields["end_date"].input_formats = ["%Y-%m-%d"]

        self.fields["end_date"].required = False
        self.fields["description"].required = False

    def clean(self):
        cleaned_data = super().clean()

        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        is_current = cleaned_data.get("is_current")

        if start_date and end_date and end_date < start_date:
            self.add_error(
                "end_date",
                "End date cannot be before the start date.",
            )

        if is_current:
            cleaned_data["end_date"] = None

        return cleaned_data


# =========================================================
# EDUCATION
# =========================================================

class EducationForm(forms.ModelForm):
    class Meta:
        model = Education
        exclude = ["profile"]

        widgets = {
            "institution": forms.TextInput(
                attrs={"placeholder": "College or university"}
            ),

            "qualification": forms.TextInput(
                attrs={
                    "placeholder": (
                        "B.Tech, B.Sc, MBA, Diploma, etc."
                    )
                }
            ),

            "field_of_study": forms.TextInput(
                attrs={"placeholder": "Field of study"}
            ),

            "start_date": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),

            "end_date": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),

            "grade": forms.TextInput(
                attrs={"placeholder": "Grade or percentage"}
            ),

            "description": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Additional details",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["start_date"].input_formats = ["%Y-%m-%d"]
        self.fields["end_date"].input_formats = ["%Y-%m-%d"]

        for field in (
            "start_date",
            "end_date",
            "field_of_study",
            "grade",
            "description",
        ):
            self.fields[field].required = False

    def clean(self):
        cleaned_data = super().clean()

        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")

        if start_date and end_date and end_date < start_date:
            self.add_error(
                "end_date",
                "End date cannot be before the start date.",
            )

        return cleaned_data


# =========================================================
# CERTIFICATIONS
# =========================================================

class CertificationForm(forms.ModelForm):
    class Meta:
        model = Certification
        exclude = ["profile"]

        widgets = {
            "name": forms.TextInput(
                attrs={"placeholder": "Certification name"}
            ),

            "issuing_organization": forms.TextInput(
                attrs={"placeholder": "Issuing organization"}
            ),

            "issue_date": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),

            "expiry_date": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),

            "credential_id": forms.TextInput(
                attrs={"placeholder": "Credential ID"}
            ),

            "credential_url": forms.URLInput(
                attrs={
                    "placeholder": "Link to your credential"
                }
            ),

            "does_not_expire": forms.CheckboxInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["issue_date"].input_formats = ["%Y-%m-%d"]
        self.fields["expiry_date"].input_formats = ["%Y-%m-%d"]

        for field in (
            "issue_date",
            "expiry_date",
            "credential_id",
            "credential_url",
        ):
            self.fields[field].required = False

    def clean(self):
        cleaned_data = super().clean()

        issue_date = cleaned_data.get("issue_date")
        expiry_date = cleaned_data.get("expiry_date")
        does_not_expire = cleaned_data.get("does_not_expire")

        if (
            issue_date
            and expiry_date
            and expiry_date < issue_date
        ):
            self.add_error(
                "expiry_date",
                "Expiry date cannot be before issue date.",
            )

        if does_not_expire:
            cleaned_data["expiry_date"] = None

        return cleaned_data


# =========================================================
# PROJECTS
# =========================================================

class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        exclude = ["profile"]

        widgets = {
            "name": forms.TextInput(
                attrs={"placeholder": "Project name"}
            ),

            "description": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": (
                        "Describe the project, technologies and results."
                    ),
                }
            ),

            "project_url": forms.URLInput(
                attrs={"placeholder": "Project URL"}
            ),

            "associated_with": forms.TextInput(
                attrs={
                    "placeholder": "Company, education or organization"
                }
            ),

            "start_date": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),

            "end_date": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["start_date"].input_formats = ["%Y-%m-%d"]
        self.fields["end_date"].input_formats = ["%Y-%m-%d"]

        for field in (
            "description",
            "project_url",
            "associated_with",
            "start_date",
            "end_date",
        ):
            self.fields[field].required = False

    def clean(self):
        cleaned_data = super().clean()

        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")

        if start_date and end_date and end_date < start_date:
            self.add_error(
                "end_date",
                "End date cannot be before the start date.",
            )

        return cleaned_data


# =========================================================
# SKILLS
# =========================================================

class ProfileSkillForm(forms.ModelForm):
    skill_name = forms.CharField(
        max_length=100,
        label="Skill",
        widget=forms.TextInput(
            attrs={
                "placeholder": (
                    "Example: Power Apps, Python, SQL, Azure"
                )
            }
        ),
    )

    class Meta:
        model = ProfileSkill
        fields = [
            "proficiency",
            "years_experience",
        ]

        widgets = {
            "proficiency": forms.Select(),
            "years_experience": forms.NumberInput(
                attrs={
                    "min": 0,
                    "max": 80,
                    "step": "0.5",
                }
            ),
        }

    def clean_skill_name(self):
        return self.cleaned_data["skill_name"].strip()


# =========================================================
# RECRUITER ROLE-SPECIFIC PROFILE
# =========================================================

class RecruiterProfileForm(forms.ModelForm):
    class Meta:
        model = RecruiterProfile

        exclude = ["user"]

        widgets = {
            "full_name": forms.TextInput(
                attrs={"placeholder": "Full name"}
            ),

            "job_title": forms.TextInput(
                attrs={
                    "placeholder": (
                        "Recruiter, Talent Acquisition Specialist, HR Manager"
                    )
                }
            ),

            "company_name": forms.TextInput(
                attrs={"placeholder": "Company name"}
            ),

            "work_email": forms.EmailInput(
                attrs={"placeholder": "Work email"}
            ),

            "location": forms.TextInput(
                attrs={"placeholder": "Recruitment location"}
            ),

            "phone_visible": forms.CheckboxInput(),

            "about": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": (
                        "Describe your recruiting experience and hiring focus."
                    ),
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field in self.fields.values():
            field.required = False


# =========================================================
# TRAINER ROLE-SPECIFIC PROFILE
# =========================================================

class TrainerProfileForm(forms.ModelForm):
    class Meta:
        model = TrainerProfile

        exclude = [
            "user",
            "approval_status",
        ]

        widgets = {
            "full_name": forms.TextInput(
                attrs={"placeholder": "Full name"}
            ),

            "headline": forms.TextInput(
                attrs={
                    "placeholder": (
                        "Example: Azure and Power Platform Trainer"
                    )
                }
            ),

            "expertise": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": (
                        "Technologies, subjects and skills you teach."
                    ),
                }
            ),

            "biography": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": (
                        "Describe your teaching experience and background."
                    ),
                }
            ),

            "years_experience": forms.NumberInput(
                attrs={"min": 0, "max": 100}
            ),

            "website": forms.URLInput(
                attrs={"placeholder": "https://yourwebsite.com"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for name, field in self.fields.items():
            if name != "years_experience":
                field.required = False


from django.contrib.auth.password_validation import validate_password


class ChangePasswordForm(forms.Form):
    current_password = forms.CharField(
        label="Current password",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "current-password"}
        ),
    )
    new_password1 = forms.CharField(
        label="New password",
        min_length=10,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password"}
        ),
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password"}
        ),
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_current_password(self):
        password = self.cleaned_data["current_password"]
        if not self.user.check_password(password):
            raise forms.ValidationError(
                "Your current password is incorrect."
            )
        return password

    def clean_new_password1(self):
        password = self.cleaned_data["new_password1"]
        validate_password(password, user=self.user)
        return password

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("new_password1")
        password2 = cleaned_data.get("new_password2")

        if password1 and password2 and password1 != password2:
            self.add_error(
                "new_password2",
                "The new passwords do not match.",
            )

        if (
            password1
            and self.user.check_password(password1)
        ):
            self.add_error(
                "new_password1",
                "Your new password must differ from your current password.",
            )

        return cleaned_data


class ForgotPasswordForm(forms.Form):
    email = forms.EmailField(
        label="Registered email",
        widget=forms.EmailInput(
            attrs={
                "placeholder": "Enter your registered email",
                "autocomplete": "email",
            }
        ),
    )


class ResetPasswordForm(forms.Form):
    code = forms.RegexField(
        regex=r"^\d{6}$",
        label="Email verification code",
        widget=forms.TextInput(
            attrs={
                "placeholder": "Enter the 6-digit OTP",
                "maxlength": "6",
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
            }
        ),
    )
    new_password1 = forms.CharField(
        label="New password",
        min_length=10,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password"}
        ),
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password"}
        ),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_new_password1(self):
        password = self.cleaned_data["new_password1"]
        if self.user:
            validate_password(password, user=self.user)
        return password

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("new_password1")
        password2 = cleaned_data.get("new_password2")

        if password1 and password2 and password1 != password2:
            self.add_error(
                "new_password2",
                "The new passwords do not match.",
            )

        if (
            password1
            and self.user
            and self.user.check_password(password1)
        ):
            self.add_error(
                "new_password1",
                "Choose a password different from your current password.",
            )

        return cleaned_data


class CompanyForm(forms.ModelForm):
    class Meta:
        model = Company
        fields = [
            "name", "logo", "cover_image", "tagline", "description",
            "industry", "company_size", "website", "headquarters",
            "founded_year",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
            "tagline": forms.TextInput(attrs={"placeholder": "What does your company do?"}),
        }


class CompanyJoinRequestForm(forms.ModelForm):
    class Meta:
        model = CompanyJoinRequest
        fields = ["message"]
        widgets = {
            "message": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Optional message to the company admin"}
            )
        }


class CompanyInviteForm(forms.Form):
    email = forms.EmailField()
    role = forms.ChoiceField(
        choices=[
            (CompanyMembership.Role.RECRUITER, "Recruiter"),
            (CompanyMembership.Role.BILLING_MANAGER, "Billing manager"),
        ]
    )


class JobPostingForm(forms.ModelForm):
    class Meta:
        model = JobPosting
        fields = [
            "title", "description", "responsibilities", "requirements",
            "qualifications", "employment_type", "work_mode", "location",
            "salary_min", "salary_max", "salary_currency", "vacancies",
            "experience_min_years", "experience_max_years",
            "skills_required", "application_deadline",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 7}),
            "responsibilities": forms.Textarea(attrs={"rows": 4}),
            "requirements": forms.Textarea(attrs={"rows": 4}),
            "qualifications": forms.Textarea(attrs={"rows": 4}),
            "skills_required": forms.Textarea(attrs={"rows": 3}),
            "application_deadline": forms.DateInput(attrs={"type": "date"}),
        }

    def clean(self):
        cleaned = super().clean()
        low = cleaned.get("salary_min")
        high = cleaned.get("salary_max")
        min_exp = cleaned.get("experience_min_years")
        max_exp = cleaned.get("experience_max_years")

        if low is not None and high is not None and high < low:
            self.add_error("salary_max", "Maximum salary must be at least the minimum salary.")

        if min_exp is not None and max_exp is not None and max_exp < min_exp:
            self.add_error(
                "experience_max_years",
                "Maximum experience must be at least minimum experience.",
            )
        return cleaned


class JobApplicationForm(forms.ModelForm):
    class Meta:
        model = JobApplication
        fields = ["resume", "cover_letter"]
        widgets = {
            "cover_letter": forms.Textarea(
                attrs={"rows": 6, "placeholder": "Tell the employer why you're a good fit."}
            )
        }

    def clean_resume(self):
        resume = self.cleaned_data["resume"]
        if resume.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Resume must be 5 MB or smaller.")
        allowed = (".pdf", ".doc", ".docx")
        if not resume.name.lower().endswith(allowed):
            raise forms.ValidationError("Upload a PDF, DOC, or DOCX resume.")
        return resume


from decimal import Decimal

from django import forms

from .models import Course, CourseLesson


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = [
            "title",
            "subtitle",
            "description",
            "category",
            "level",
            "thumbnail",
            "price",
            "is_free",
        ]
        widgets = {
            "title": forms.TextInput(attrs={
                "placeholder": "e.g. Complete Python Development",
            }),
            "subtitle": forms.TextInput(attrs={
                "placeholder": "What will learners achieve?",
            }),
            "description": forms.Textarea(attrs={"rows": 6}),
            "category": forms.TextInput(attrs={
                "placeholder": "e.g. Python, DevOps, Power Platform",
            }),
            "price": forms.NumberInput(attrs={
                "min": "0",
                "step": "0.01",
            }),
        }

    def clean(self):
        cleaned = super().clean()
        is_free = cleaned.get("is_free")
        price = cleaned.get("price")

        if price is not None and price < Decimal("0.00"):
            self.add_error("price", "Price cannot be negative.")

        if is_free:
            cleaned["price"] = Decimal("0.00")
        elif price is not None and price <= Decimal("0.00"):
            self.add_error(
                "price",
                "Enter a price greater than zero or select Free course.",
            )

        return cleaned


class CourseLessonForm(forms.ModelForm):
    class Meta:
        model = CourseLesson
        fields = [
            "title",
            "description",
            "content_type",
            "video_file",
            "pdf_file",
            "text_content",
            "allow_pdf_download",
            "is_preview",
            "order",
            "duration_minutes",
        ]
        widgets = {
            "title": forms.TextInput(attrs={
                "placeholder": "Lesson title",
            }),
            "description": forms.Textarea(attrs={"rows": 3}),
            "text_content": forms.Textarea(attrs={"rows": 10}),
            "order": forms.NumberInput(attrs={"min": 1}),
            "duration_minutes": forms.NumberInput(attrs={"min": 0}),
        }

    def clean(self):
        cleaned = super().clean()
        content_type = cleaned.get("content_type")

        video_file = cleaned.get("video_file")
        pdf_file = cleaned.get("pdf_file")
        text_content = cleaned.get("text_content")

        # For edits, a file may already exist and not be re-uploaded.
        if self.instance and self.instance.pk:
            video_file = video_file or self.instance.video_file
            pdf_file = pdf_file or self.instance.pdf_file
            text_content = text_content or self.instance.text_content

        if content_type == CourseLesson.ContentType.VIDEO:
            if not video_file:
                self.add_error("video_file", "Upload a video for this lesson.")

        elif content_type == CourseLesson.ContentType.PDF:
            if not pdf_file:
                self.add_error("pdf_file", "Upload a PDF for this lesson.")

        elif content_type == CourseLesson.ContentType.TEXT:
            if not text_content or not text_content.strip():
                self.add_error(
                    "text_content",
                    "Enter the text content for this lesson.",
                )

        if content_type != CourseLesson.ContentType.PDF:
            cleaned["allow_pdf_download"] = False

        if content_type != CourseLesson.ContentType.VIDEO:
            cleaned["video_file"] = video_file

        if content_type != CourseLesson.ContentType.PDF:
            cleaned["pdf_file"] = pdf_file

        return cleaned

    def clean_video_file(self):
        file = self.cleaned_data.get("video_file")
        if file and file.size > 1024 * 1024 * 1024:
            raise forms.ValidationError("Video file must be 1 GB or smaller.")
        if file and not file.name.lower().endswith(
            (".mp4", ".webm", ".ogg", ".mov", ".m4v")
        ):
            raise forms.ValidationError(
                "Supported video extensions: MP4, WebM, OGG, MOV, M4V."
            )
        return file

    def clean_pdf_file(self):
        file = self.cleaned_data.get("pdf_file")
        if file and file.size > 50 * 1024 * 1024:
            raise forms.ValidationError("PDF must be 50 MB or smaller.")
        if file and not file.name.lower().endswith(".pdf"):
            raise forms.ValidationError("Upload a PDF file.")
        return file
    

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Course, CertificateSettings


class CourseDiscountForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = [
            "discount_percentage",
            "discount_start",
            "discount_end",
        ]
        widgets = {
            "discount_percentage": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": "0",
                    "max": "100",
                    "step": "0.01",
                }
            ),
            "discount_start": forms.DateTimeInput(
                attrs={
                    "class": "form-control",
                    "type": "datetime-local",
                },
                format="%Y-%m-%dT%H:%M",
            ),
            "discount_end": forms.DateTimeInput(
                attrs={
                    "class": "form-control",
                    "type": "datetime-local",
                },
                format="%Y-%m-%dT%H:%M",
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name in ("discount_start", "discount_end"):
            self.fields[field_name].input_formats = [
                "%Y-%m-%dT%H:%M",
                "%Y-%m-%d %H:%M:%S",
            ]

            value = getattr(self.instance, field_name, None)
            if value:
                if timezone.is_aware(value):
                    value = timezone.localtime(value)
                self.initial[field_name] = value.strftime(
                    "%Y-%m-%dT%H:%M"
                )

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("discount_start")
        end = cleaned.get("discount_end")

        if start and end and end <= start:
            raise ValidationError(
                "The discount end must be after its start."
            )

        if self.instance.is_free:
            percentage = cleaned.get("discount_percentage")
            if percentage and percentage > 0:
                raise ValidationError(
                    "Free courses cannot have a price discount."
                )

        return cleaned


class CertificateSettingsForm(forms.ModelForm):
    class Meta:
        model = CertificateSettings
        fields = [
            "organization_name",
            "organization_website",
            "organization_logo",
            "certificate_title",
            "certificate_description",
            "signatory_name",
            "signatory_designation",
            "signature_image",
            "accent_color",
        ]
        widgets = {
            "organization_name": forms.TextInput(
                attrs={"class": "form-control"}
            ),
            "organization_website": forms.URLInput(
                attrs={"class": "form-control"}
            ),
            "organization_logo": forms.ClearableFileInput(
                attrs={"class": "form-control"}
            ),
            "certificate_title": forms.TextInput(
                attrs={"class": "form-control"}
            ),
            "certificate_description": forms.Textarea(
                attrs={"class": "form-control", "rows": 4}
            ),
            "signatory_name": forms.TextInput(
                attrs={"class": "form-control"}
            ),
            "signatory_designation": forms.TextInput(
                attrs={"class": "form-control"}
            ),
            "signature_image": forms.ClearableFileInput(
                attrs={"class": "form-control"}
            ),
            "accent_color": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "type": "color",
                }
            ),
        }

    def clean_accent_color(self):
        color = self.cleaned_data["accent_color"]

        if len(color) != 7 or not color.startswith("#"):
            raise ValidationError(
                "Enter a valid hexadecimal color."
            )

        try:
            int(color[1:], 16)
        except ValueError:
            raise ValidationError(
                "Enter a valid hexadecimal color."
            )

        return color


# ============================================================
# RESUME BUILDER FORM
# ============================================================

from django import forms
from .models import Resume


class ResumeForm(forms.ModelForm):

    class Meta:
        model = Resume
        fields = [
            "title",
            "template",
            "full_name",
            "email",
            "phone",
            "location",
            "headline",
            "professional_summary",
            "linkedin_url",
            "github_url",
            "portfolio_url",
            "website",
            "accent_color",
        ]

        widgets = {
            "professional_summary": forms.Textarea(
                attrs={"rows": 5}
            ),
            "accent_color": forms.TextInput(
                attrs={"type": "color"}
            ),
        }

    def clean_title(self):
        title = self.cleaned_data["title"].strip()

        if not title:
            raise forms.ValidationError("Resume title is required.")

        return title


from django import forms
from .models import JobPlan, ProfessionalPremiumPlan


class PlatformUserFilterForm(forms.Form):
    q = forms.CharField(required=False)
    role = forms.ChoiceField(
        required=False,
        choices=[("", "All roles")] + list(
            __import__("core.models", fromlist=["User"]).User.Role.choices
        ),
    )
    status = forms.ChoiceField(
        required=False,
        choices=[
            ("", "All accounts"),
            ("active", "Active"),
            ("inactive", "Suspended"),
            ("unapproved", "Not approved"),
        ],
    )


class JobPlanAdminForm(forms.ModelForm):
    class Meta:
        model = JobPlan
        fields = [
            "name", "code", "description", "price", "currency",
            "billing_period_days", "active_job_slots", "is_free", "is_active",
        ]


class PremiumPlanAdminForm(forms.ModelForm):
    class Meta:
        model = ProfessionalPremiumPlan
        fields = [
            "name", "code", "description", "price",
            "currency", "duration_days", "is_active",
        ]
