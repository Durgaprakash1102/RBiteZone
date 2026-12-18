
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F, Sum
from django.http import HttpResponseForbidden, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST, require_GET

from .forms_ads import AdvertisementForm
from .models import Advertisement


def is_platform_superuser(user):
    return (
        user.is_authenticated
        and (
            user.is_superuser
            or getattr(user, "role", None) == "SUPERUSER"
        )
    )


def superuser_required(view_func):
    def wrapper(request, *args, **kwargs):
        if not is_platform_superuser(request.user):
            return HttpResponseForbidden(
                "You do not have permission to manage advertisements."
            )
        return view_func(request, *args, **kwargs)

    return login_required(wrapper)


@superuser_required
def advertisement_dashboard(request):

    ads = Advertisement.objects.all()

    total_ads = ads.count()
    active_ads = sum(1 for ad in ads if ad.is_currently_active)

    total_impressions = ads.aggregate(
        total=Sum("impressions")
    )["total"] or 0

    total_clicks = ads.aggregate(
        total=Sum("clicks")
    )["total"] or 0

    ctr = (
        round(total_clicks / total_impressions * 100, 2)
        if total_impressions else 0
    )

    context = {
        "ads": ads,
        "total_ads": total_ads,
        "active_ads": active_ads,
        "total_impressions": total_impressions,
        "total_clicks": total_clicks,
        "ctr": ctr,
    }

    return render(
        request,
        "core/ads/dashboard.html",
        context,
    )


@superuser_required
def advertisement_create(request):

    if request.method == "POST":
        form = AdvertisementForm(
            request.POST,
            request.FILES,
        )

        if form.is_valid():
            ad = form.save(commit=False)
            ad.created_by = request.user
            ad.save()

            messages.success(
                request,
                "Advertisement created successfully."
            )

            return redirect("core:advertisement_dashboard")

    else:
        form = AdvertisementForm()

    return render(
        request,
        "core/ads/form.html",
        {
            "form": form,
            "page_title": "Create advertisement",
        },
    )


@superuser_required
def advertisement_edit(request, ad_id):

    ad = get_object_or_404(
        Advertisement,
        id=ad_id,
    )

    if request.method == "POST":
        form = AdvertisementForm(
            request.POST,
            request.FILES,
            instance=ad,
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                "Advertisement updated successfully."
            )

            return redirect("core:advertisement_dashboard")

    else:
        form = AdvertisementForm(instance=ad)

    return render(
        request,
        "core/ads/form.html",
        {
            "form": form,
            "ad": ad,
            "page_title": "Edit advertisement",
        },
    )


@superuser_required
@require_POST
def advertisement_delete(request, ad_id):

    ad = get_object_or_404(
        Advertisement,
        id=ad_id,
    )

    ad.delete()

    messages.success(
        request,
        "Advertisement deleted successfully."
    )

    return redirect("core:advertisement_dashboard")


@superuser_required
@require_POST
def advertisement_toggle(request, ad_id):

    ad = get_object_or_404(
        Advertisement,
        id=ad_id,
    )

    ad.is_active = not ad.is_active
    ad.save(update_fields=["is_active", "updated_at"])

    messages.success(
        request,
        "Advertisement status updated."
    )

    return redirect("core:advertisement_dashboard")



@require_POST
def advertisement_impression(request, ad_id):

    ad = get_object_or_404(
        Advertisement,
        id=ad_id,
    )

    if not ad.is_currently_active:
        return JsonResponse(
            {"success": False},
            status=404,
        )

    Advertisement.objects.filter(
        id=ad.id,
    ).update(
        impressions=F("impressions") + 1
    )

    return JsonResponse({"success": True})

@require_GET
def advertisement_click(request, ad_id):

    ad = get_object_or_404(
        Advertisement,
        id=ad_id,
    )

    if not ad.is_currently_active:
        return redirect("core:feed")

    Advertisement.objects.filter(
        id=ad.id,
    ).update(
        clicks=F("clicks") + 1
    )

    return HttpResponseRedirect(ad.destination_url)
