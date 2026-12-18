
from django.urls import path
from . import views

app_name = "core"

urlpatterns = [
    # =====================================================
    # HOME
    # =====================================================
    path(
        "",
        views.home,
        name="home",
    ),

    # =====================================================
    # REGISTRATION
    # =====================================================
    path(
        "register/professional/",
        views.register_role,
        {"role": "professional"},
        name="register_professional",
    ),
    path(
        "register/recruiter/",
        views.register_role,
        {"role": "recruiter"},
        name="register_recruiter",
    ),
    path(
        "register/trainer/",
        views.register_role,
        {"role": "trainer"},
        name="register_trainer",
    ),

    # Registration email verification
    path(
        "register/verify-email/",
        views.verify_registration,
        name="verify_registration",
    ),
    path(
        "register/resend-otp/",
        views.resend_registration_otp,
        name="resend_registration_otp",
    ),

path(
    "platform-admin/trainers/create/",
    views.admin_create_trainer,
    name="admin_create_trainer",
),
    # =====================================================
    # LOGIN AND LOGOUT
    # =====================================================
    path(
        "login/",
        views.login_view,
        name="login",
    ),
    path(
        "login/verify-email/",
        views.verify_login,
        name="verify_login",
    ),
    path(
        "login/resend-otp/",
        views.resend_login_otp,
        name="resend_login_otp",
    ),
    path(
        "logout/",
        views.logout_view,
        name="logout",
    ),

    # =====================================================
    # DASHBOARD
    # =====================================================
    path(
        "dashboard/",
        views.dashboard,
        name="dashboard",
    ),

    # =====================================================
    # SHARED PROFILE
    # Professionals, Recruiters and Trainers
    # =====================================================
    path(
        "profile/edit/",
        views.my_profile,
        name="my_profile",
    ),
    path(
        "profile/<str:username>/",
        views.public_profile,
        name="public_profile",
    ),
    path(
        "profile/<str:username>/contact/",
        views.view_contact,
        name="view_contact",
    ),

    # =====================================================
    # PROFILE SECTIONS
    # =====================================================
    path(
        "profile/section/<str:section>/",
        views.edit_section,
        name="add_section",
    ),
    path(
        "profile/section/<str:section>/<int:pk>/edit/",
        views.edit_section,
        name="edit_section",
    ),
    path(
        "profile/section/<str:section>/<int:pk>/delete/",
        views.delete_section,
        name="delete_section",
    ),

    # =====================================================
    # ROLE-SPECIFIC PROFILE
    # Recruiter and Trainer details
    # =====================================================
    path(
        "account/profile/edit/",
        views.role_profile_edit,
        name="role_profile_edit",
    ),

    # =====================================================
    # PEOPLE DIRECTORY
    # =====================================================
    path(
        "people/",
        views.people_directory,
        name="people_directory",
    ),
    
# Password management
path(
    "account/change-password/",
    views.change_password,
    name="change_password",
),
path(
    "account/forgot-password/",
    views.forgot_password,
    name="forgot_password",
),
path(
    "account/reset-password/",
    views.reset_password,
    name="reset_password",
),

    # Companies
    path("companies/", views.company_directory, name="company_directory"),
    path("companies/mine/", views.my_companies, name="my_companies"),
    path("companies/create/", views.company_create, name="company_create"),
    path("companies/<slug:slug>/", views.company_detail, name="company_detail"),
    path("companies/<slug:slug>/edit/", views.company_edit, name="company_edit"),

    # Company membership
    path(
        "companies/<slug:slug>/request-join/",
        views.company_request_join,
        name="company_request_join",
    ),
    path(
        "companies/<slug:slug>/join-requests/",
        views.company_join_requests,
        name="company_join_requests",
    ),
    path(
        "companies/<slug:slug>/join-requests/<int:request_id>/<str:decision>/",
        views.company_review_join_request,
        name="company_review_join_request",
    ),
    path(
        "companies/<slug:slug>/invite/",
        views.company_invite_member,
        name="company_invite_member",
    ),
    path(
        "company-invitations/<uuid:token>/accept/",
        views.company_accept_invitation,
        name="company_accept_invitation",
    ),
    path(
        "companies/<slug:slug>/members/",
        views.company_members,
        name="company_members",
    ),
    path(
        "companies/<slug:slug>/members/<int:membership_id>/remove/",
        views.company_remove_member,
        name="company_remove_member",
    ),

    # Jobs
    path("jobs/", views.job_list, name="job_list"),
    path(
    "jobs/saved/",
    views.saved_jobs_list,
    name="saved_jobs",
),
path(
    "jobs/alerts/",
    views.job_alerts,
    name="job_alerts",
),
path(
    "jobs/<int:job_id>/save/",
    views.saved_job_toggle,
    name="saved_job_toggle",
),
path(
    "jobs/save-external/",
    views.saved_external_job_toggle,
    name="saved_external_job_toggle",
),

path(
    "jobs/<int:job_id>/save/",
    views.saved_job_toggle,
    name="saved_job_toggle",
),
    path("jobs/<slug:slug>/", views.job_detail, name="job_detail"),
    path("jobs/<slug:slug>/apply/", views.job_apply, name="job_apply"),
    path("applications/mine/", views.my_applications, name="my_applications"),
    path(
        "companies/<slug:slug>/jobs/",
        views.company_job_list,
        name="company_jobs",
    ),
    path(
        "companies/<slug:slug>/jobs/create/",
        views.job_create,
        name="job_create",
    ),
    path(
        "companies/<slug:slug>/jobs/<int:job_id>/edit/",
        views.job_edit,
        name="job_edit",
    ),
    path(
        "companies/<slug:slug>/jobs/<int:job_id>/publish/",
        views.job_publish,
        name="job_publish",
    ),
    path(
        "companies/<slug:slug>/jobs/<int:job_id>/close/",
        views.job_close,
        name="job_close",
    ),
    path(
        "companies/<slug:slug>/applications/",
        views.company_applications,
        name="company_applications",
    ),
    path(
        "companies/<slug:slug>/applications/<int:application_id>/status/",
        views.application_update_status,
        name="application_update_status",
    ),

    # Subscription and billing
    path(
        "companies/<slug:slug>/billing/plans/",
        views.subscription_plans,
        name="subscription_plans",
    ),
    path(
        "companies/<slug:slug>/billing/checkout/<int:plan_id>/",
        views.subscription_checkout,
        name="subscription_checkout",
    ),
    path(
        "companies/<slug:slug>/billing/verify/",
        views.subscription_verify_payment,
        name="subscription_verify_payment",
    ),
path(
    "companies/<slug:slug>/applications/<int:application_id>/resume/",
    views.application_resume_download,
    name="application_resume_download",
),

    # =====================================================
    # SOCIAL NETWORK
    # =====================================================
    path("network/", views.network_home, name="network_home"),
    path(
        "network/connect/<int:user_id>/",
        views.connection_request_send,
        name="connection_request_send",
    ),
    path(
        "network/requests/<int:request_id>/<str:decision>/",
        views.connection_request_review,
        name="connection_request_review",
    ),
    path(
        "network/requests/<int:request_id>/withdraw/",
        views.connection_request_withdraw,
        name="connection_request_withdraw",
    ),
    path(
        "network/follow/<int:user_id>/",
        views.user_follow_toggle,
        name="user_follow_toggle",
    ),

    # =====================================================
    # SOCIAL FEED
    # =====================================================
    path("feed/", views.feed_home, name="feed_home"),
    path("feed/post/", views.feed_post_create, name="feed_post_create"),
    path(
        "feed/post/<int:post_id>/",
        views.feed_post_detail,
        name="feed_post_detail",
    ),
    path(
        "feed/post/<int:post_id>/likes/",
        views.feed_post_likes,
        name="feed_post_likes",
    ),
    path(
        "feed/<int:post_id>/like/",
        views.feed_like_toggle,
        name="feed_like_toggle",
    ),
    path(
        "feed/<int:post_id>/comment/",
        views.feed_comment_create,
        name="feed_comment_create",
    ),
    path(
        "feed/<int:post_id>/share/",
        views.feed_share,
        name="feed_share",
    ),
    path(
        "feed/live-updates/",
        views.feed_live_updates,
        name="feed_live_updates",
    ),

    # =====================================================
    # NOTIFICATIONS
    # =====================================================
    path(
        "notifications/",
        views.feed_notifications,
        name="feed_notifications",
    ),

    # =====================================================
    # COMPANY FOLLOW
    # Keep your existing company routes as well.
    # =====================================================
    path(
        "companies/<slug:slug>/follow/",
        views.company_follow_toggle,
        name="company_follow_toggle",
    ),
    
# =====================================================
# CHAT
# =====================================================
path("chat/", views.chat_home, name="chat_home"),
path(
    "chat/<int:user_id>/",
    views.chat_home,
    name="chat_conversation",
),
path(
    "chat/<int:user_id>/messages/",
    views.chat_messages_api,
    name="chat_messages_api",
),
path(
    "chat/<int:user_id>/send/",
    views.chat_send_message,
    name="chat_send_message",
),
path(
    "chat/sidebar-api/",
    views.chat_sidebar_api,
    name="chat_sidebar_api",
),

path(
    "chat/unread-count/",
    views.chat_unread_count_api,
    name="chat_unread_count_api",
),
path("premium/", views.premium_plans, name="premium_plans"),
path(
    "premium/checkout/<int:plan_id>/",
    views.premium_checkout,
    name="premium_checkout",
),
path(
    "premium/verify/",
    views.premium_verify_payment,
    name="premium_verify_payment",
),
path(
    "premium/dashboard/",
    views.premium_dashboard,
    name="premium_dashboard",
),
# ============================================================
# COURSES
# ============================================================

path(
    "courses/",
    views.course_catalog,
    name="course_catalog",
),
path(
    "courses/<slug:slug>/",
    views.course_detail,
    name="course_detail",
),
path(
    "courses/<slug:slug>/purchase/",
    views.course_purchase,
    name="course_purchase",
),
path(
    "courses/<slug:slug>/verify-payment/",
    views.course_verify_payment,
    name="course_verify_payment",
),
path(
    "courses/<slug:slug>/enroll/",
    views.course_enroll_free,
    name="course_enroll_free",
),

# Learner dashboard and lesson viewer
path(
    "my-learning/",
    views.my_learning,
    name="my_learning",
),
path(
    "learn/<slug:slug>/",
    views.course_learn,
    name="course_learn",
),
path(
    "learn/lessons/<int:lesson_id>/file/<str:kind>/",
    views.course_lesson_file,
    name="course_lesson_file",
),
path(
    "learn/lessons/<int:lesson_id>/complete/",
    views.course_mark_lesson_complete,
    name="course_mark_lesson_complete",
),
path(
    "learn/lessons/<int:lesson_id>/position/",
    views.course_lesson_position,
    name="course_lesson_position",
),

# Trainer dashboard and course management
path(
    "trainer/courses/",
    views.trainer_course_list,
    name="trainer_course_list",
),
path(
    "trainer/courses/create/",
    views.trainer_course_create,
    name="trainer_course_create",
),
path(
    "trainer/courses/<int:course_id>/edit/",
    views.trainer_course_edit,
    name="trainer_course_edit",
),
path(
    "trainer/courses/<int:course_id>/unpublish/",
    views.trainer_course_unpublish,
    name="trainer_course_unpublish",
),
path(
    "trainer/courses/<int:course_id>/lessons/create/",
    views.trainer_lesson_create,
    name="trainer_lesson_create",
),
path(
    "trainer/lessons/<int:lesson_id>/edit/",
    views.trainer_lesson_edit,
    name="trainer_lesson_edit",
),
path(
    "trainer/lessons/<int:lesson_id>/delete/",
    views.trainer_lesson_delete,
    name="trainer_lesson_delete",
),
 path(
        "courses/<slug:slug>/discount/",
        views.course_discount_edit,
        name="course_discount_edit",
    ),

    path(
        "platform/certificate-settings/",
        views.certificate_settings_edit,
        name="certificate_settings",
    ),

    path(
        "my-certificates/",
        views.my_certificates,
        name="my_certificates",
    ),

    path(
        "certificates/<uuid:certificate_id>/download/",
        views.certificate_download,
        name="certificate_download",
    ),

    path(
        "verify-certificate/<uuid:certificate_id>/",
        views.certificate_verify,
        name="certificate_verify",
    ),
    path(
    "courses/<slug:slug>/discount/",
    views.course_discount_edit,
    name="course_discount_edit",
),
path(
    "superuser/external-jobs/",
    views.external_jobs_management,
    name="external_jobs_management",
),
# Professional job discovery

# Platform admin company moderation
path(
    "platform-admin/companies/",
    views.company_moderation,
    name="company_moderation",
),
path(
    "platform-admin/companies/<int:company_id>/action/",
    views.company_moderation_action,
    name="company_moderation_action",
),
path(
    "analytics/",
    views.analytics_dashboard,
    name="analytics",
),

# ============================================================
# PREMIUM RESUME BUILDER
# ============================================================

path(
    "professional/resumes/",
    views.resume_list,
    name="resume_list",
),
path(
    "professional/resumes/create/",
    views.resume_create,
    name="resume_create",
),
path(
    "professional/resumes/<int:pk>/edit/",
    views.resume_edit,
    name="resume_edit",
),
path(
    "professional/resumes/<int:pk>/preview/",
    views.resume_preview,
    name="resume_preview",
),
path(
    "professional/resumes/<int:pk>/download/",
    views.resume_download,
    name="resume_download",
),
path(
    "professional/resumes/<int:pk>/duplicate/",
    views.resume_duplicate,
    name="resume_duplicate",
),
path(
    "professional/resumes/<int:pk>/default/",
    views.resume_set_default,
    name="resume_set_default",
),
path(
    "professional/resumes/<int:pk>/delete/",
    views.resume_delete,
    name="resume_delete",
),

# ============================================================
# PLATFORM ADMINISTRATION
# ============================================================

path("about/", views.about, name="about"),
path("contact/", views.contact, name="contact"),
path("how-it-works/", views.how_it_works, name="how_it_works"),

path("privacy-policy/", views.privacy_policy, name="privacy_policy"),
path("terms/", views.terms, name="terms"),
path("cookie-policy/", views.cookie_policy, name="cookie_policy"),
path("disclaimer/", views.disclaimer, name="disclaimer"),
path("refund-policy/", views.refund_policy, name="refund_policy"),
path("community-guidelines/", views.community_guidelines, name="community_guidelines"),
 path(
        "superuser/register/",
        views.superuser_register,
        name="superuser_register",
    ),
path(
    "platform-admin/",
    views.platform_admin_dashboard,
    name="platform_admin_dashboard",
),

path(
    "platform-admin/users/",
    views.platform_users,
    name="platform_users",
),
path(
    "platform-admin/users/<int:user_id>/action/",
    views.platform_user_action,
    name="platform_user_action",
),

path(
    "platform-admin/jobs/",
    views.platform_jobs,
    name="platform_jobs",
),
path(
    "platform-admin/jobs/<int:job_id>/action/",
    views.platform_job_action,
    name="platform_job_action",
),

path(
    "platform-admin/courses/",
    views.platform_courses,
    name="platform_courses",
),
path(
    "platform-admin/courses/<int:course_id>/action/",
    views.platform_course_action,
    name="platform_course_action",
),

path(
    "platform-admin/payments/",
    views.platform_payments,
    name="platform_payments",
),
path(
    "platform-admin/subscriptions/",
    views.platform_subscriptions,
    name="platform_subscriptions",
),

path(
    "platform-admin/plans/",
    views.platform_plans,
    name="platform_plans",
),
path(
    "platform-admin/plans/jobs/create/",
    views.platform_job_plan_edit,
    name="platform_job_plan_create",
),
path(
    "platform-admin/plans/jobs/<int:plan_id>/edit/",
    views.platform_job_plan_edit,
    name="platform_job_plan_edit",
),
path(
    "platform-admin/plans/premium/create/",
    views.platform_premium_plan_edit,
    name="platform_premium_plan_create",
),
path(
    "platform-admin/plans/premium/<int:plan_id>/edit/",
    views.platform_premium_plan_edit,
    name="platform_premium_plan_edit",
),

path(
    "platform-admin/audit-logs/",
    views.platform_audit_logs,
    name="platform_audit_logs",
),

]

from . import views_ads


urlpatterns += [
    # Superuser advertisement management
    path(
        "superuser/advertisements/",
        views_ads.advertisement_dashboard,
        name="advertisement_dashboard",
    ),

    path(
        "superuser/advertisements/create/",
        views_ads.advertisement_create,
        name="advertisement_create",
    ),

    path(
        "superuser/advertisements/<int:ad_id>/edit/",
        views_ads.advertisement_edit,
        name="advertisement_edit",
    ),

    path(
        "superuser/advertisements/<int:ad_id>/delete/",
        views_ads.advertisement_delete,
        name="advertisement_delete",
    ),

    path(
        "superuser/advertisements/<int:ad_id>/toggle/",
        views_ads.advertisement_toggle,
        name="advertisement_toggle",
    ),

    # Public tracking endpoints
    path(
        "ads/<int:ad_id>/impression/",
        views_ads.advertisement_impression,
        name="advertisement_impression",
    ),

    path(
        "ads/<int:ad_id>/click/",
        views_ads.advertisement_click,
        name="advertisement_click",
    ),
]
