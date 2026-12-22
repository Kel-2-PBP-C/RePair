from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.http import JsonResponse
from django.db import transaction

from accounts.utils import profile_initials
from keranjang.models import CartItem
from profile_post.views import _get_user_contact
from .bid_serializer import (
    create_offer_from_bid,
    find_active_offer_pair,
    get_barter_viewer_state,
    sync_offer_from_bid,
)
from .forms import BidForm
from .models import Barter, Bid


def barter_detail(request, pk):
    barter = get_object_or_404(
        Barter.objects.select_related('owner', 'owner__profile'), pk=pk,
    )
    other_items = Barter.objects.filter(
        owner=barter.owner, status=Barter.StatusChoices.AVAILABLE,
    ).exclude(pk=pk)[:6]
    state = get_barter_viewer_state(barter, request.user)
    bid_form = (
        BidForm(auto_id='%', instance=state['active_bid'])
        if state['active_bid'] is not None
        else BidForm(auto_id='%')
    )
    return render(request, 'barter_details/details.html', {
        'barter': barter,
        'profile_initials': profile_initials(barter.owner),
        'preferred_contact': _get_user_contact(barter.owner),
        'other_items': other_items,
        'bid_form': bid_form,
        'in_cart': state['in_cart'],
        'has_active_offer': state['user_has_offered'],
        'active_bid': state['active_bid'],
        'is_selected_offerer': state['is_selected_offerer'],
        'owner_to_offerer_review': state['owner_to_offerer_review'],
        'offerer_to_owner_review': state['offerer_to_owner_review'],
    })


@require_POST
def submit_bid_ajax(request, pk):
    if not request.user.is_authenticated:
        return JsonResponse({'message': 'Kamu harus login sebelum mengajukan penawaran!'}, status=401)

    target = get_object_or_404(Barter, pk=pk)

    if target.owner == request.user:
        return JsonResponse({'message': 'Kamu tidak bisa mengajukan penawaran untuk barang sendiri!'}, status=403)
    if target.status != Barter.StatusChoices.AVAILABLE:
        return JsonResponse(
            {'message': 'Penawaran hanya dapat diajukan untuk barang yang tersedia.'},
            status=400,
        )

    form = BidForm(request.POST)
    if form.is_valid():
        bid_fields = {
            'replacement_type': form.cleaned_data.get('replacement_type') or Bid.ReplacementType.GOODS,
            'replacement_item': form.cleaned_data['replacement_item'],
            'replacement_description': form.cleaned_data['replacement_description'],
            'replacement_thumbnail': form.cleaned_data['replacement_thumbnail'],
            'replacement_location': form.cleaned_data['replacement_location'],
            'replacement_location_code': form.cleaned_data['replacement_location_code'],
            'replacement_category': form.cleaned_data['replacement_category'],
            'condition': form.cleaned_data['condition'],
        }
        with transaction.atomic():
            target = Barter.objects.select_for_update().get(pk=pk)
            if target.status != Barter.StatusChoices.AVAILABLE:
                return JsonResponse(
                    {'message': 'Penawaran hanya dapat diajukan untuk barang yang tersedia.'},
                    status=400,
                )
            active_bid, active_offer = find_active_offer_pair(target, request.user)
            if active_bid is not None or active_offer is not None:
                if active_bid is not None:
                    for field, value in bid_fields.items():
                        setattr(active_bid, field, value)
                    active_bid.save()
                    if active_offer is not None:
                        sync_offer_from_bid(active_bid, active_offer)
                    else:
                        create_offer_from_bid(active_bid)
                else:
                    active_bid = Bid.objects.create(
                        target=target, bidder=request.user, **bid_fields,
                    )
                    sync_offer_from_bid(active_bid, active_offer)
                updated = True
            else:
                active_bid = Bid.objects.create(
                    target=target, bidder=request.user, **bid_fields,
                )
                create_offer_from_bid(active_bid)
                updated = False

            if not target.is_profile_post:
                target.is_profile_post = True
                target.save(update_fields=['is_profile_post', 'updated_at'])
            CartItem.objects.get_or_create(user=request.user, barter=target)

        return JsonResponse(
            {
                'message': 'Penawaran berhasil diperbarui!' if updated else 'Penawaran berhasil diajukan!',
                'updated': updated,
            },
            status=200 if updated else 201,
        )

    return JsonResponse({'errors': form.errors.get_json_data()}, status=400)


@require_POST
def cancel_bid_ajax(request, pk):
    if not request.user.is_authenticated:
        return JsonResponse({'message': 'Kamu harus login terlebih dahulu.'}, status=401)

    target = get_object_or_404(Barter, pk=pk)
    if target.status != Barter.StatusChoices.AVAILABLE:
        return JsonResponse(
            {'message': 'Penawaran hanya dapat dibatalkan saat barang masih tersedia.'},
            status=400,
        )

    with transaction.atomic():
        target = Barter.objects.select_for_update().get(pk=pk)
        if target.status != Barter.StatusChoices.AVAILABLE:
            return JsonResponse(
                {'message': 'Penawaran hanya dapat dibatalkan saat barang masih tersedia.'},
                status=400,
            )
        active_bid, active_offer = find_active_offer_pair(target, request.user)
        if active_bid is None and active_offer is None:
            return JsonResponse(
                {'message': 'Tidak ada penawaran aktif untuk dibatalkan.'},
                status=404,
            )
        if active_offer is not None:
            active_offer.delete()
        if active_bid is not None:
            active_bid.delete()

    return JsonResponse({'message': 'Penawaran berhasil dibatalkan.'}, status=200)

@require_POST
def delete_barter_ajax(request, pk):
    if not request.user.is_authenticated:
        return JsonResponse({'message':'Kamu harus login terlebih dahulu'}, status=401)
    
    barter= get_object_or_404(Barter, pk=pk, owner=request.user)
    barter.delete()
    return JsonResponse({
        'message': 'Barang berhasil dihapus',
        'redirect_url': reverse('add_items:create'), #ini nanti diganti ke landing page aja
    }, status=200)
