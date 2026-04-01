
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db.models import Q, Sum, Count, Avg
from django.core.paginator import Paginator
from django.views.decorators.http import require_http_methods
from decimal import Decimal
from .models import (
    CustomUser, Category, Product, Comment,
    Cart, CartItem, Order, OrderItem, ProductLike, RecentlyViewed,
    Wishlist, CompareList, ProductQuestion, ProductAnswer,
    Coupon, RefundRequest, DeliveryAddress,
    CustomUser, Card, Transaction, EmailOTP,
     ActivityLog,
)

from django.views.decorators.http import require_POST

from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone

from collections import defaultdict

from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateformat import format as date_format
from django.utils.timezone import localdate




def is_admin(user):
    """Admin panel uchun — admin yoki is_staff"""
    return user.is_authenticated and (user.role == 'admin' or user.is_staff)

def is_seller(user):
    """Mahsulot qo'shish/tahrirlash uchun — seller, admin, is_staff"""
    return user.is_authenticated and (user.role in ('seller', 'admin') or user.is_staff)



@user_passes_test(is_seller, login_url='login')
def product_create_view(request):
    categories = Category.objects.all()

    if request.method == 'POST':
        name        = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        price       = request.POST.get('price', '0')
        stock       = request.POST.get('stock', '0')
        category_id = request.POST.get('category')
        image       = request.FILES.get('image')

        if request.user.role == 'admin' or request.user.is_staff:
            is_active = request.POST.get('is_active') == 'on'
        else:
            is_active = True

        if not name or not price:
            messages.error(request, "Nomi va narxi kiritilishi shart!")
            return render(request, 'products/product_form.html', {
                'categories': categories, 'action': "Qo'shish"
            })

        import time
        slug = name.lower().replace(' ', '-').replace("'", '')[:45] + f'-{int(time.time())}'

        product = Product.objects.create(
            name        = name,
            slug        = slug,
            description = description,
            price       = price,
            stock       = stock,
            is_active   = is_active,
            category_id = category_id or None,
            seller      = request.user, 
        )
        if image:
            product.image = image
            product.save()

        messages.success(request, f"✅ '{product.name}' mahsuloti qo'shildi!")
        return redirect('product-detail', pk=product.pk)

    return render(request, 'products/product_form.html', {
        'categories': categories,
        'action':     "Qo'shish",
    })


@user_passes_test(is_seller, login_url='login')
def product_edit_view(request, pk):
    product    = get_object_or_404(Product, pk=pk)
    categories = Category.objects.all()

    if request.user.role == 'seller' and product.seller != request.user:
        messages.error(request, "Bu mahsulotni tahrirlash huquqingiz yo'q!")
        return redirect('product-list')

    if request.method == 'POST':
        product.name        = request.POST.get('name', product.name).strip()
        product.description = request.POST.get('description', product.description)
        product.price       = request.POST.get('price', product.price)
        product.stock       = request.POST.get('stock', product.stock)
        product.is_active   = request.POST.get('is_active') == 'on'
        cat_id              = request.POST.get('category')
        product.category_id = cat_id if cat_id else None

        if 'image' in request.FILES:
            if product.image:
                try:
                    import os
                    os.remove(product.image.path)
                except Exception:
                    pass
            product.image = request.FILES['image']

        product.save()
        messages.success(request, f"✅ '{product.name}' yangilandi!")
        return redirect('product-detail', pk=product.pk)

    return render(request, 'products/product_form.html', {
        'product':    product,
        'categories': categories,
        'action':     'Tahrirlash',
    })

@user_passes_test(is_seller, login_url='login')
def product_delete_view(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == 'POST':
        name = product.name
        product.delete()
        messages.success(request, f"🗑️ '{name}' o'chirildi!")
        return redirect('product-list')
    return render(request, 'products/product_confirm_delete.html', {'product': product})

def product_list_view(request):
    user = request.user
    if user.is_authenticated and (user.role == 'admin' or user.is_staff):
        qs = Product.objects.all().select_related('category', 'seller')
    elif user.is_authenticated and user.role == 'seller':
        qs = Product.objects.filter(seller=user).select_related('category', 'seller')
    else:
        qs = Product.objects.filter(is_active=True).select_related('category', 'seller')

    categories = Category.objects.all()
    search    = request.GET.get('search', '')
    category  = request.GET.get('category', '')
    min_price = request.GET.get('min_price', '')
    max_price = request.GET.get('max_price', '')
    sort      = request.GET.get('sort', '')

    if search:
        qs = qs.filter(Q(name__icontains=search) | Q(description__icontains=search))
    if category:
        qs = qs.filter(category__slug=category)
    if min_price:
        qs = qs.filter(price__gte=min_price)
    if max_price:
        qs = qs.filter(price__lte=max_price)

    sort_map = {
        'price_asc':  'price',
        'price_desc': '-price',
        'newest':     '-created_at',
    }
    qs = qs.order_by(sort_map.get(sort, '-created_at'))

    liked_ids = set()
    if user.is_authenticated:
        liked_ids = set(ProductLike.objects.filter(user=user).values_list('product_id', flat=True))

    for p in qs:
        p.is_liked = p.pk in liked_ids
        p.likes_count = p.likes.count()
        p.comments_count = p.comments.count()

    paginator = Paginator(qs, 20)
    page = request.GET.get('page', 1)
    products = paginator.get_page(page)

    cart_count = 0
    if user.is_authenticated:
        try:
            cart_count = user.cart.items.count()
        except:
            pass

    return render(request, 'products/list.html', {
        'products':   products,
        'categories': categories,
        'cart_count': cart_count,
    })


def product_detail_view(request, pk):
    if request.user.is_authenticated and (
            request.user.role in ('seller', 'admin') or request.user.is_staff
    ):
        product = get_object_or_404(Product, pk=pk)
    else:
        product = get_object_or_404(Product, pk=pk, is_active=True)

    if request.user.is_authenticated:
        RecentlyViewed.objects.update_or_create(
            user=request.user, product=product
        )

    product.is_liked = False
    if request.user.is_authenticated:
        product.is_liked = ProductLike.objects.filter(user=request.user, product=product).exists()
    product.likes_count = product.likes.count()

    related = Product.objects.filter(
        category=product.category, is_active=True
    ).exclude(pk=pk)[:4]

    cart_count = 0
    if request.user.is_authenticated:
        try: cart_count = request.user.cart.items.count()
        except: pass

    return render(request, 'products/detail.html', {
        'product': product,
        'related_products': related,
        'cart_count': cart_count,
    })


@login_required
def product_like_view(request, pk):
    product = get_object_or_404(Product, pk=pk)
    like, created = ProductLike.objects.get_or_create(user=request.user, product=product)
    if not created:
        like.delete()
    return redirect(request.META.get('HTTP_REFERER', 'product-list'))


@login_required
def recently_viewed_view(request):
    items = RecentlyViewed.objects.filter(
        user=request.user
    ).select_related('product').order_by('-viewed_at')[:20]
    return render(request, 'products/recently_viewed.html', {'recently_viewed': items})


@login_required
def comment_create_view(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    if request.method == 'POST':
        text   = request.POST.get('text', '').strip()
        rating = int(request.POST.get('rating', 5))
        if text:
            Comment.objects.create(
                user=request.user,
                product=product,
                text=text,
                rating=max(1, min(5, rating)),
            )
            messages.success(request, "Sharh qo'shildi!")
    return redirect('product-detail', pk=product_id)


@login_required
def comment_edit_view(request, pk):
    comment = get_object_or_404(Comment, pk=pk)
    if comment.user != request.user and not request.user.is_staff:
        messages.error(request, "Ruxsat yo'q!")
        return redirect('product-list')
    if request.method == 'POST':
        comment.text   = request.POST.get('text', '').strip()
        comment.rating = int(request.POST.get('rating', comment.rating))
        comment.save()
        messages.success(request, "Sharh yangilandi!")
        return redirect('product-detail', pk=comment.product.pk)
    return render(request, 'products/comment_edit.html', {'comment': comment})


@login_required
def comment_delete_view(request, pk):
    comment = get_object_or_404(Comment, pk=pk)

    if request.user != comment.user and request.user.role != 'seller':
        messages.error(request, "Ruxsat yo'q!")
        return redirect('product-detail', pk=comment.product.pk)

    if request.method == 'POST':
        product_pk = comment.product.pk
        comment.delete()
        messages.success(request, "Sharh o'chirildi.")
        return redirect('product-detail', pk=product_pk)

    return redirect('product-detail', pk=comment.product.pk)

def get_or_create_cart(user):
    cart, _ = Cart.objects.get_or_create(user=user)
    return cart


@login_required
def cart_view(request):
    cart = get_or_create_cart(request.user)
    cart_count = cart.items.count()
    return render(request, 'cart/cart.html', {'cart': cart, 'cart_count': cart_count})


@login_required
def cart_add_view(request):
    if request.method == 'POST':
        product_id = request.POST.get('product')
        quantity   = int(request.POST.get('quantity', 1))
        product    = get_object_or_404(Product, pk=product_id, is_active=True)
        cart       = get_or_create_cart(request.user)

        item, created = CartItem.objects.get_or_create(cart=cart, product=product)
        if not created:
            item.quantity += quantity
        else:
            item.quantity = quantity
        item.save()
        messages.success(request, f"'{product.name}' savatga qo'shildi!")
    return redirect(request.META.get('HTTP_REFERER', 'cart'))


@login_required
def cart_item_update_view(request, pk):
    item = get_object_or_404(CartItem, pk=pk, cart__user=request.user)
    if request.method == 'POST':
        quantity = int(request.POST.get('quantity', 1))
        if quantity <= 0:
            item.delete()
        else:
            item.quantity = quantity
            item.save()
    return redirect('cart')


@login_required
def cart_clear_view(request):
    if request.method == 'POST':
        cart = get_or_create_cart(request.user)
        cart.items.all().delete()
        messages.success(request, "Savat tozalandi!")
    return redirect('cart')

@login_required
def order_create_view(request):
    cart = get_or_create_cart(request.user)
    if not cart.items.exists():
        messages.error(request, "Savat bo'sh!")
        return redirect('cart')

    user_cards = request.user.cards.all()
    saved_addresses = DeliveryAddress.objects.filter(user=request.user)

    if request.method == 'POST':

        address_id = request.POST.get('address_id')
        address    = request.POST.get('address', '').strip()

        if address_id:
            addr_obj = DeliveryAddress.objects.filter(pk=address_id, user=request.user).first()
            if addr_obj:
                address = addr_obj.full_address()

        if not address:
            messages.error(request, "Manzil kiritilishi shart!")
            return render(request, 'create.html', {
                'cart': cart,
                'user_cards': user_cards,
                'saved_addresses': saved_addresses,
            })

        card_id = request.POST.get('card_id')
        pin     = request.POST.get('pin', '').strip()

        try:
            card = request.user.cards.get(id=card_id)
        except Card.DoesNotExist:
            messages.error(request, "Karta tanlanmadi!")
            return render(request, 'create.html', {
                'cart': cart,
                'user_cards': user_cards,
                'saved_addresses': saved_addresses,
            })

        if card.pin_code != pin:
            messages.error(request, "PIN kod noto'g'ri!")
            _log(request.user, 'pay_failed', "Noto'g'ri PIN — buyurtma berilmadi", request)
            return render(request, 'create.html', {
                'cart': cart,
                'user_cards': user_cards,
                'saved_addresses': saved_addresses,
            })

        total    = cart.get_total()
        discount = Decimal(request.session.get('coupon_discount', 0))
        to_pay   = max(Decimal('0'), total - discount)

        if card.balance < to_pay:
            messages.error(
                request,
                f"Mablag' yetarli emas! "
                f"Kartada: {card.balance:,.0f} so'm, "
                f"Kerak: {to_pay:,.0f} so'm"
            )
            return render(request, 'create.html', {
                'cart': cart,
                'user_cards': user_cards,
                'saved_addresses': saved_addresses,
            })


        order = Order.objects.create(
            user=request.user,
            address=address,
            total_price=to_pay,
            status='processing',
            paid_with_card=card,
        )


        for item in cart.items.select_related('product'):
            OrderItem.objects.create(
                order=order,
                product=item.product,
                product_name=item.product.name,
                price=item.product.price,
                quantity=item.quantity,
            )
            item.product.stock = max(0, item.product.stock - item.quantity)
            item.product.save()


        card.balance -= to_pay
        card.save()


        for item in order.items.select_related('product__seller'):

            if not item.product or not item.product.seller:
                continue

            seller      = item.product.seller
            seller_card = seller.cards.first()
            item_total  = item.price * item.quantity

            if seller_card:
                seller_card.balance += item_total
                seller_card.save()

            Transaction.objects.create(
                from_card = card,
                to_card   = seller_card,
                amount    = item_total,
                type      = 'purchase'
            )


            _log(
                seller,
                'order_paid',
                f"Buyurtma #{order.id} dan {item_total:,.0f} so'm tushdi "
                f"(xaridor: {request.user.username})",
                request
            )

        request.session.pop('coupon_code', None)
        request.session.pop('coupon_discount', None)


        cart.items.all().delete()


        _log(
            request.user,
            'order_paid',
            f"Buyurtma #{order.id} — {to_pay:,.0f} so'm (karta *{card.card_number[-4:]})",
            request
        )

        messages.success(
            request,
            f"✅ Buyurtma #{order.id} tasdiqlandi! "
            f"{to_pay:,.0f} so'm kartangizdan yechildi."
        )
        return redirect('order-detail', pk=order.pk)

    return render(request, 'create.html', {
        'cart': cart,
        'user_cards': user_cards,
        'saved_addresses': saved_addresses,
    })

@login_required
def order_list_view(request):
    orders = Order.objects.filter(user=request.user).prefetch_related('items__product').order_by('-created_at')
    return render(request, 'order_list.html', {'orders': orders})



@login_required
def order_cancel_view(request, pk):
    order = get_object_or_404(Order, pk=pk, user=request.user)
    if request.method == 'POST':
        if order.status in ('pending', 'processing'):
            order.status = 'cancelled'
            order.save()
            messages.success(request, "Buyurtma bekor qilindi!")
        else:
            messages.error(request, "Bu buyurtmani bekor qilib bo'lmaydi!")
    return redirect('order-detail', pk=pk)

def seller_required(view_func):
    @login_required
    def wrapper(request, *args, **kwargs):
        if request.user.role not in ('seller', 'admin') and not request.user.is_staff:
            return redirect('product-list')
        return view_func(request, *args, **kwargs)
    wrapper.__name__ = view_func.__name__
    return wrapper


@require_POST
@login_required
def order_status_update(request, pk):
    order = get_object_or_404(Order, pk=pk)

    is_admin_user = request.user.is_staff or request.user.role == 'admin'
    is_seller_user = (
        request.user.role == 'seller' and
        order.items.filter(product__seller=request.user).exists()
    )

    if not (is_admin_user or is_seller_user):
        messages.error(request, "Ruxsat yo'q!")
        return redirect('seller-orders')

    new_status = request.POST.get('status')
    valid_statuses = ['pending', 'processing', 'shipped', 'delivered', 'cancelled']

    if new_status in valid_statuses:
        order.status = new_status
        order.save(update_fields=['status'])
        messages.success(request, f"✅ Buyurtma #{order.id} holati → {new_status}")

    next_url = request.META.get('HTTP_REFERER', '')
    return redirect(next_url) if next_url else redirect('seller-orders')



@seller_required
def seller_orders(request):
    user = request.user
    is_admin_user = user.is_staff or user.role == 'admin'

    if is_admin_user:
        orders_qs = Order.objects.all()
    else:
        orders_qs = Order.objects.filter(
            items__product__seller=user
        ).distinct()

    orders_qs = orders_qs.prefetch_related(
        'items__product__seller',
        'refund_requests'
    ).select_related('user').order_by('-created_at')

    current_status = request.GET.get('status', '').strip()
    if current_status:
        orders_qs = orders_qs.filter(status=current_status)

    search = request.GET.get('search', '').strip()
    if search:
        orders_qs = orders_qs.filter(
            Q(id__icontains=search) |
            Q(user__username__icontains=search) |
            Q(user__first_name__icontains=search) |
            Q(user__last_name__icontains=search)
        )

    base_qs = (
        Order.objects.all() if is_admin_user
        else Order.objects.filter(items__product__seller=user).distinct()
    )
    stats = {
        'total':      base_qs.count(),
        'pending':    base_qs.filter(status='pending').count(),
        'processing': base_qs.filter(status='processing').count(),
        'delivered':  base_qs.filter(status='delivered').count(),
        'revenue':    base_qs.filter(status='delivered').aggregate(
                          total=Sum('total_price'))['total'] or 0,
    }

    pending_refunds_count = (
        RefundRequest.objects.filter(status='pending').count()
        if is_admin_user else
        RefundRequest.objects.filter(
            status='pending',
            order__items__product__seller=user
        ).distinct().count()
    )

    paginator = Paginator(orders_qs, 20)
    orders = paginator.get_page(request.GET.get('page', 1))

    return render(request, 'seller_orders.html', {
        'orders': orders,
        'stats': stats,
        'current_status': current_status,
        'pending_refunds_count': pending_refunds_count,
    })



@require_POST
@login_required
def order_status_update(request, pk):
    order = get_object_or_404(Order, pk=pk)

    is_admin_user = request.user.is_staff or request.user.role == 'admin'

    is_seller_user = (
        request.user.role == 'seller' and
        order.items.filter(
            product__seller=request.user,
            product__isnull=False
        ).exists()
    )

    if not (is_admin_user or is_seller_user):
        messages.error(request, "Ruxsat yo'q! Siz bu buyurtmaning selleri emassiz.")
        return redirect('seller-orders')

    new_status = request.POST.get('status')
    valid_statuses = ['pending', 'processing', 'shipped', 'delivered', 'cancelled']

    if new_status in valid_statuses:
        old_status = order.status
        order.status = new_status
        order.save(update_fields=['status', 'updated_at'])
        messages.success(
            request,
            f"✅ Buyurtma #{order.id} holati: {old_status} → {new_status}"
        )
    else:
        messages.error(request, "Noto'g'ri status!")

    next_url = request.META.get('HTTP_REFERER', '')
    return redirect(next_url) if next_url else redirect('seller-orders')



@login_required
def admin_orders(request):
    if not (request.user.is_staff or request.user.role == 'admin'):
        messages.error(request, "Ruxsat yo'q!")
        return redirect('product-list')

    orders_qs = Order.objects.all().prefetch_related(
        'items__product', 'refund_requests'
    ).select_related('user').order_by('-created_at')

    current_status = request.GET.get('status', '').strip()
    if current_status:
        orders_qs = orders_qs.filter(status=current_status)

    search = request.GET.get('search', '').strip()
    if search:
        orders_qs = orders_qs.filter(
            Q(id__icontains=search) |
            Q(user__username__icontains=search) |
            Q(user__first_name__icontains=search)
        )

    stats = {
        'total':      Order.objects.count(),
        'pending':    Order.objects.filter(status='pending').count(),
        'processing': Order.objects.filter(status='processing').count(),
        'delivered':  Order.objects.filter(status='delivered').count(),
        'revenue':    Order.objects.filter(status='delivered').aggregate(
                          total=Sum('total_price'))['total'] or 0,
    }

    paginator = Paginator(orders_qs, 20)
    orders = paginator.get_page(request.GET.get('page', 1))

    return render(request, 'auth/admin_dashboard.html', {
        'orders': orders,
        'stats': stats,
        'current_status': current_status,
    })


@login_required
def order_detail_view(request, pk):
    user = request.user
    is_admin_user = user.is_staff or user.role == 'admin'
    is_seller_user = user.role == 'seller'

    if is_admin_user:
        order = get_object_or_404(Order, pk=pk)
    elif is_seller_user:
        order = get_object_or_404(
            Order, pk=pk,
            items__product__seller=user
        )
    else:

        order = get_object_or_404(Order, pk=pk, user=user)

    return render(request, 'order_detail.html', {'order': order})

@seller_required
def seller_refunds(request):
    user = request.user

    if user.is_staff or user.role == 'admin':
        refunds_qs = RefundRequest.objects.all()
    else:
        refunds_qs = RefundRequest.objects.filter(
            order__items__product__seller=user
        ).distinct()

    status = request.GET.get('status')
    if status:
        refunds_qs = refunds_qs.filter(status=status)

    order_id = request.GET.get('order')
    if order_id:
        refunds_qs = refunds_qs.filter(order__pk=order_id)

    refunds_qs = refunds_qs.select_related(
        'user', 'order__user'
    ).prefetch_related(
        'order__items__product__seller'
    ).order_by('-created_at')

    if user.is_staff or user.role == 'admin':
        pending_refunds_count = RefundRequest.objects.filter(status='pending').count()
    else:
        pending_refunds_count = RefundRequest.objects.filter(
            status='pending',
            order__items__product__seller=user
        ).distinct().count()

    return render(request, 'seller_refunds.html', {
        'refunds': refunds_qs,
        'current_status': status,
        'pending_refunds_count': pending_refunds_count,
    })


@seller_required
def seller_refund_update(request, pk):
    refund = get_object_or_404(RefundRequest, pk=pk)
    user = request.user

    if not (user.is_staff or user.role == 'admin'):
        return redirect('seller-refunds')

    if request.method == 'POST':
        new_status   = request.POST.get('status')
        admin_note   = request.POST.get('admin_note', '').strip()
        order_status = request.POST.get('order_status', '').strip()

        valid_refund = ('pending', 'approved', 'rejected', 'completed')
        valid_order  = [s[0] for s in Order.STATUS_CHOICES]

        if new_status in valid_refund:
            refund.status = new_status
        if admin_note:
            refund.admin_note = admin_note
        refund.save()

        if order_status and order_status in valid_order:
            refund.order.status = order_status
            refund.order.save()

    return redirect('seller-refunds')


@login_required
def refund_request_view(request, order_id):

    order = get_object_or_404(Order, pk=order_id, user=request.user)


    if order.status != 'delivered':
        messages.error(request, "Faqat yetkazib berilgan buyurtmalarni qaytarish mumkin!")
        return redirect('order-detail', pk=order_id)


    existing = RefundRequest.objects.filter(
        order=order,
        status__in=['pending', 'approved']
    ).first()
    if existing:
        messages.warning(request, "Bu buyurtma uchun qaytarish so'rovi allaqachon yuborilgan!")
        return redirect('order-detail', pk=order_id)

    if request.method == 'POST':
        reason = request.POST.get('reason', '').strip()
        if not reason:
            messages.error(request, "Qaytarish sababini kiriting!")
            return render(request, 'refund_request.html', {'order': order})

        refund = RefundRequest.objects.create(
            order=order,
            user=request.user,
            reason=reason,
        )
        _log(request.user, 'refund_request', f"Buyurtma #{order.id}", request)
        messages.success(
            request,
            f"✅ Qaytarish so'rovi #{refund.id} yuborildi. Tez orada ko'rib chiqiladi."
        )
        return redirect('order-detail', pk=order_id)

    return render(request, 'refund_request.html', {'order': order})


def get_client_ip(request):

    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR') or None


def log_activity(user, action, description='', request=None):

    try:
        ip = get_client_ip(request) if request else None
        ActivityLog.objects.create(
            user=user,
            action=action,
            description=description,
            ip_address=ip,
        )
    except Exception:

        pass


@login_required
def activity_log_view(request):

    is_admin_view = False
    target_user   = request.user


    if request.user.is_staff or getattr(request.user, 'role', '') == 'admin':
        uid = request.GET.get('user_id')
        if uid:
            target_user   = get_object_or_404(CustomUser, pk=uid)
            is_admin_view = True


    qs = ActivityLog.objects.filter(user=target_user).select_related('user')

    action_filter = request.GET.get('action', 'all')
    if action_filter and action_filter != 'all':
        qs = qs.filter(action=action_filter)


    base_qs = ActivityLog.objects.filter(user=target_user)
    stats = {
        'total':     base_qs.count(),
        'orders':    base_qs.filter(action__in=['order_create', 'order_paid']).count(),
        'transfers': base_qs.filter(action='transfer').count(),
        'logins':    base_qs.filter(action='login').count(),
    }


    paginator = Paginator(qs, 20)
    page_obj  = paginator.get_page(request.GET.get('page', 1))

    today     = localdate()
    yesterday = today.replace(day=today.day - 1) if today.day > 1 else None
    grouped   = defaultdict(list)

    for log in page_obj:
        log_date = localdate(log.created_at)
        if log_date == today:
            label = 'Bugun'
        elif yesterday and log_date == yesterday:
            label = 'Kecha'
        else:
            label = date_format(log_date, 'd F Y')
        grouped[label].append(log)

    return render(request, 'auth/activity_log.html', {
        'grouped_logs':   dict(grouped),
        'page_obj':       page_obj,
        'stats':          stats,
        'action_choices': ActivityLog.ACTION_TYPES,
        'is_admin_view':  is_admin_view,
        'target_user':    target_user,
    })


def is_admin(user):
    return user.is_staff

@login_required
def wishlist_view(request):
    items = Wishlist.objects.filter(user=request.user).select_related('product__category')
    cart_count = 0
    try:
        cart_count = request.user.cart.items.count()
    except:
        pass
    return render(request, 'wishlist.html', {
        'wishlist_items': items,
        'cart_count': cart_count,
    })


@login_required
def wishlist_toggle_view(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    item, created = Wishlist.objects.get_or_create(user=request.user, product=product)
    if not created:
        item.delete()
        messages.info(request, f"'{product.name}' wishlistdan olib tashlandi.")
    else:
        log_activity(request.user, 'wishlist_add', f"'{product.name}' qo'shildi", request)
        messages.success(request, f"'{product.name}' wishlistga qo'shildi! ❤️")
    return redirect(request.META.get('HTTP_REFERER', 'wishlist'))


@login_required
def wishlist_add_to_cart_view(request, item_id):

    from .models import Cart, CartItem
    wish_item = get_object_or_404(Wishlist, pk=item_id, user=request.user)
    cart, _ = Cart.objects.get_or_create(user=request.user)
    cart_item, created = CartItem.objects.get_or_create(cart=cart, product=wish_item.product)
    if not created:
        cart_item.quantity += 1
        cart_item.save()
    messages.success(request, f"'{wish_item.product.name}' savatga qo'shildi!")
    return redirect('wishlist')

@login_required
def compare_view(request):
    compare_list, _ = CompareList.objects.get_or_create(user=request.user)
    products = compare_list.products.all().select_related('category')

    for p in products:
        p.avg_rating = p.comments.aggregate(avg=Avg('rating'))['avg'] or 0
        p.review_count = p.comments.count()

    return render(request, 'compare.html', {
        'products': products,
        'can_add_more': products.count() < 3,
    })


@login_required
def compare_add_view(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    compare_list, _ = CompareList.objects.get_or_create(user=request.user)
    if compare_list.products.count() >= 3:
        messages.warning(request, "Taqqoslash ro'yxatiga maksimum 3 ta mahsulot qo'shish mumkin!")
    elif product in compare_list.products.all():
        messages.info(request, "Bu mahsulot allaqachon taqqoslash ro'yxatida!")
    else:
        compare_list.products.add(product)
        messages.success(request, f"'{product.name}' taqqoslashga qo'shildi!")
    return redirect(request.META.get('HTTP_REFERER', 'compare'))


@login_required
def compare_remove_view(request, product_id):
    compare_list, _ = CompareList.objects.get_or_create(user=request.user)
    product = get_object_or_404(Product, pk=product_id)
    compare_list.products.remove(product)
    messages.info(request, f"'{product.name}' taqqoslashdan olib tashlandi.")
    return redirect('compare')


@login_required
def compare_clear_view(request):
    compare_list, _ = CompareList.objects.get_or_create(user=request.user)
    compare_list.products.clear()
    messages.success(request, "Taqqoslash ro'yxati tozalandi!")
    return redirect('compare')

@login_required
def question_create_view(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    if request.method == 'POST':
        text = request.POST.get('text', '').strip()
        if text:
            ProductQuestion.objects.create(
                product=product,
                user=request.user,
                text=text,
            )
            messages.success(request, "Savolingiz qabul qilindi! Tez orada javob beramiz.")
        else:
            messages.error(request, "Savol matni bo'sh bo'lishi mumkin emas!")
    return redirect('product-detail', pk=product_id)

@login_required
def answer_create_view(request, question_id):

    question = get_object_or_404(ProductQuestion, pk=question_id)

    if request.user.role != 'seller':
        messages.error(request, "Faqat sellerlar javob bera oladi!")
        return redirect('product-detail', pk=question.product.pk)

    if request.method == 'POST':
        text = request.POST.get('text', '').strip()
        if text:
            ProductAnswer.objects.create(
                question        = question,
                user            = request.user,
                text            = text,
                is_staff_answer = False,
            )
            messages.success(request, "✅ Javob qo'shildi!")

    return redirect('product-detail', pk=question.product.pk)


@login_required
def question_delete_view(request, pk):
    question = get_object_or_404(ProductQuestion, pk=pk)
    if question.user != request.user and not request.user.is_staff:
        messages.error(request, "Ruxsat yo'q!")
        return redirect('product-list')
    product_pk = question.product.pk
    if request.method == 'POST':
        question.delete()
        messages.success(request, "Savol o'chirildi!")
    return redirect('product-detail', pk=product_pk)

@login_required
def apply_coupon_view(request):
    """AJAX yoki form orqali kupon tekshirish"""
    if request.method == 'POST':
        code = request.POST.get('coupon_code', '').strip().upper()
        try:
            coupon = Coupon.objects.get(code=code)
            valid, msg = coupon.is_valid()
            if valid:
                from .models import Cart
                try:
                    cart = request.user.cart
                    total = cart.get_total()
                    if total < coupon.min_order_amount:
                        messages.error(request, f"Kupon uchun minimal buyurtma: {coupon.min_order_amount:,.0f} so'm")
                    else:
                        discount = coupon.calculate_discount(total)
                        request.session['coupon_code'] = code
                        request.session['coupon_discount'] = float(discount)
                        messages.success(request, f"Kupon qo'llanildi! Chegirma: {discount:,.0f} so'm 🎉")
                except:
                    messages.error(request, "Savat topilmadi!")
            else:
                messages.error(request, f"Kupon xato: {msg}")
        except Coupon.DoesNotExist:
            messages.error(request, "Bunday kupon mavjud emas!")
    return redirect(request.META.get('HTTP_REFERER', 'cart'))


@login_required
def remove_coupon_view(request):
    request.session.pop('coupon_code', None)
    request.session.pop('coupon_discount', None)
    messages.info(request, "Kupon olib tashlandi.")
    return redirect('cart')

@login_required
def address_list_view(request):
    addresses = DeliveryAddress.objects.filter(user=request.user)
    return render(request, 'address_list.html', {'addresses': addresses})


@login_required
def address_create_view(request):
    if request.method == 'POST':
        addr = DeliveryAddress.objects.create(
            user=request.user,
            title=request.POST.get('title', 'Manzil'),
            full_name=request.POST.get('full_name', ''),
            phone=request.POST.get('phone', ''),
            city=request.POST.get('city', ''),
            district=request.POST.get('district', ''),
            street=request.POST.get('street', ''),
            zip_code=request.POST.get('zip_code', ''),
            is_default=request.POST.get('is_default') == 'on',
        )
        messages.success(request, f"'{addr.title}' manzili qo'shildi!")
        next_url = request.POST.get('next', 'address-list')
        return redirect(next_url)
    return render(request, 'address_form.html', {'action': 'Qo\'shish'})


@login_required
def address_edit_view(request, pk):
    addr = get_object_or_404(DeliveryAddress, pk=pk, user=request.user)
    if request.method == 'POST':
        addr.title      = request.POST.get('title', addr.title)
        addr.full_name  = request.POST.get('full_name', addr.full_name)
        addr.phone      = request.POST.get('phone', addr.phone)
        addr.city       = request.POST.get('city', addr.city)
        addr.district   = request.POST.get('district', addr.district)
        addr.street     = request.POST.get('street', addr.street)
        addr.zip_code   = request.POST.get('zip_code', addr.zip_code)
        addr.is_default = request.POST.get('is_default') == 'on'
        addr.save()
        messages.success(request, "Manzil yangilandi!")
        return redirect('address-list')
    return render(request, 'address_form.html', {'action': 'Tahrirlash', 'address': addr})


@login_required
def address_delete_view(request, pk):
    addr = get_object_or_404(DeliveryAddress, pk=pk, user=request.user)
    if request.method == 'POST':
        addr.delete()
        messages.success(request, "Manzil o'chirildi!")
    return redirect('address-list')


@login_required
def address_set_default_view(request, pk):
    addr = get_object_or_404(DeliveryAddress, pk=pk, user=request.user)
    DeliveryAddress.objects.filter(user=request.user, is_default=True).update(is_default=False)
    addr.is_default = True
    addr.save()
    messages.success(request, f"'{addr.title}' asosiy manzil qilib belgilandi!")
    return redirect('address-list')


def send_otp_email(user):
    EmailOTP.objects.filter(user=user).delete()
    otp = EmailOTP.objects.create(user=user)
    send_mail(
        subject='ShopUz — Tasdiqlash kodi',
        message=(
            f"Assalomu alaykum, {user.first_name or user.username}!\n\n"
            f"Sizning tasdiqlash kodingiz:\n\n"
            f"        {otp.code}\n\n"
            f"Kod 10 daqiqa amal qiladi.\n"
            f"Agar siz so'rov yubormagan bo'lsangiz, bu xatni e'tiborsiz qoldiring.\n\n"
            f"— ShopUz jamoasi"
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )


def _log(user, action, desc='', request=None):
    """ActivityLog yozish uchun qisqa yordamchi"""
    ip = None
    if request:
        ip = request.META.get('HTTP_X_FORWARDED_FOR', request.META.get('REMOTE_ADDR'))
    ActivityLog.objects.create(user=user, action=action, description=desc, ip_address=ip)


def register_view(request):
    if request.user.is_authenticated:
        return redirect('user_dashboard')

    if request.method == 'POST':
        data = request.POST

        if data['password'] != data['password2']:
            messages.error(request, "Parollar mos kelmadi!")
            return render(request, 'auth/register.html')

        if CustomUser.objects.filter(username=data['username']).exists():
            messages.error(request, "Bu username band!")
            return render(request, 'auth/register.html')

        if data.get('email') and CustomUser.objects.filter(email=data['email']).exists():
            messages.error(request, "Bu email allaqachon ro'yxatdan o'tgan!")
            return render(request, 'auth/register.html')

        card_number = data.get('card_number', '').strip()
        if card_number and Card.objects.filter(card_number=card_number).exists():
            messages.error(request, "Bu karta raqami band!")
            return render(request, 'auth/register.html')


        user = CustomUser.objects.create_user(
            username   = data['username'],
            email      = data.get('email', ''),
            password   = data['password'],
            first_name = data.get('first_name', ''),
            last_name  = data.get('last_name', ''),
            phone      = data.get('phone', ''),
            role       = data.get('role', 'user'),
        )


        if card_number:
            card = Card.objects.create(
                user        = user,
                card_number = card_number,
                pin_code    = data.get('pin', '0000'),
                balance     = Decimal('0.00'),
            )
            request.session['card_id'] = card.id

        login(request, user)
        _log(user, 'register', request=request)


        if user.email:
            try:
                send_otp_email(user)
                return redirect('verify-otp')
            except Exception:
                pass

        messages.success(request, f"Xush kelibsiz, {user.username}!")
        return redirect('user_dashboard')

    return render(request, 'auth/register.html')



def login_view(request):
    if request.user.is_authenticated:
        return redirect('user_dashboard')

    if request.method == 'POST':
        identifier = request.POST.get('username', '').strip()
        password   = request.POST.get('password', '')

        user = None


        card = Card.objects.filter(card_number=identifier).select_related('user').first()
        if card:
            user = authenticate(request, username=card.user.username, password=password)
            if user:
                request.session['card_id'] = card.id


        if not user:
            user = authenticate(request, username=identifier, password=password)
            if user:
                first_card = user.cards.first()
                if first_card:
                    request.session['card_id'] = first_card.id

        if user:
            login(request, user)
            _log(user, 'login', request=request)


            if user.is_staff or user.role == 'admin':
                return redirect('admin_dashboard')
            elif user.role == 'seller':
                return redirect('product-list')
            else:
                return redirect('user_dashboard')

        messages.error(request, "Karta raqami / username yoki parol xato!")

    return render(request, 'auth/login.html')

def logout_view(request):
    if request.method == 'POST':
        if request.user.is_authenticated:
            _log(request.user, 'logout', request=request)
        logout(request)
        request.session.flush()
    return redirect('login')


@login_required
def verify_otp_view(request):
    user = request.user

    if request.method == 'POST':
        entered = request.POST.get('code', '').strip()
        try:
            otp = EmailOTP.objects.get(user=user)
        except EmailOTP.DoesNotExist:
            messages.error(request, "Kod topilmadi. Qayta yuborish tugmasini bosing.")
            return render(request, 'auth/verify_otp.html', {'email': user.email})

        if otp.is_expired():
            otp.delete()
            messages.error(request, "Kodning muddati tugagan! Yangi kod yuborildi.")
            try:
                send_otp_email(user)
            except Exception:
                pass
            return render(request, 'auth/verify_otp.html', {'email': user.email})

        if entered == otp.code:
            otp.delete()
            messages.success(request, "Kod tasdiqlandi! ✅ Xush kelibsiz!")
            return redirect('user_dashboard')
        else:
            messages.error(request, "Kod noto'g'ri! Qayta urinib ko'ring.")

    return render(request, 'auth/verify_otp.html', {'email': user.email})



@login_required
def resend_otp_view(request):
    user = request.user
    if not user.email:
        messages.error(request, "Profilingizda email manzil yo'q!")
        return redirect('profile')
    try:
        send_otp_email(user)
        messages.success(request, f"Yangi kod {user.email} ga yuborildi!")
    except Exception as e:
        messages.error(request, f"Xat yuborishda xato: {e}")
    return redirect('verify-otp')



@login_required
def user_dashboard(request):

    if request.user.role == 'seller':
        return redirect('seller-dashboard')
    if request.user.is_staff or request.user.role == 'admin':
        return redirect('admin-dashboard')

    card_id = request.session.get('card_id')
    if not card_id:
        first_card = request.user.cards.first()
        if not first_card:
            messages.error(request, "Sizga hech qanday karta biriktirilmagan!")
            return redirect('profile')
        card_id = first_card.id
        request.session['card_id'] = card_id

    my_card = Card.objects.get(id=card_id)

    if request.method == 'POST':
        action = request.POST.get('action')


        if action == 'deposit':
            try:
                amount = Decimal(request.POST.get('amount', '0'))
                if amount <= 0:
                    raise ValueError
                my_card.balance += amount
                my_card.save()
                Transaction.objects.create(to_card=my_card, amount=amount, type='deposit')
                _log(request.user, 'deposit', f"{amount:,.0f} UZS qo'shildi", request)
                messages.success(request, f"{amount:,.0f} UZS hisobga qo'shildi!")
            except Exception:
                messages.error(request, "Noto'g'ri summa!")
            return redirect('user_dashboard')


        elif action == 'transfer':
            try:
                target_num = request.POST.get('target', '').strip()
                amount     = Decimal(request.POST.get('amount', '0'))
                to_card    = Card.objects.filter(card_number=target_num).first()

                if not to_card:
                    messages.error(request, "Karta topilmadi!")
                elif to_card == my_card:
                    messages.error(request, "O'z kartangizga o'tkazma qilib bo'lmaydi!")
                elif amount <= 0:
                    messages.error(request, "Noto'g'ri summa!")
                elif my_card.balance < amount:
                    messages.error(request, "Mablag' yetarli emas!")
                else:
                    my_card.balance -= amount
                    to_card.balance += amount
                    my_card.save()
                    to_card.save()
                    Transaction.objects.create(
                        from_card=my_card, to_card=to_card, amount=amount, type='transfer'
                    )
                    _log(request.user, 'transfer',
                         f"{amount:,.0f} UZS → {target_num}", request)
                    messages.success(request, f"{amount:,.0f} UZS — {target_num} ga o'tkazildi!")
            except Exception:
                messages.error(request, "Noto'g'ri ma'lumot!")
            return redirect('user_dashboard')


    transactions = Transaction.objects.filter(
        Q(from_card=my_card) | Q(to_card=my_card)
    ).order_by('-date')[:20]

    return render(request, 'auth/user_dashboard.html', {
        'card'        : my_card,
        'transactions': transactions,
        'all_cards'   : request.user.cards.all(),
    })


@login_required
def profile_view(request):
    if request.method == 'POST':
        user = request.user
        user.first_name = request.POST.get('first_name', '')
        user.last_name  = request.POST.get('last_name', '')
        user.email      = request.POST.get('email', '')
        user.phone      = request.POST.get('phone', '')
        user.bio        = request.POST.get('bio', '')
        if 'avatar' in request.FILES:
            user.avatar = request.FILES['avatar']
        user.save()
        _log(user, 'profile_update', request=request)
        messages.success(request, "Profil yangilandi!")
        return redirect('profile')

    card_id = request.session.get('card_id')
    my_card = Card.objects.filter(id=card_id).first() if card_id else None


    user = request.user
    if user.is_staff or user.role == 'admin':
        bank_url = 'admin-dashboard'
    elif user.role == 'seller':
        bank_url = 'seller-dashboard'
    else:
        bank_url = 'user_dashboard'

    return render(request, 'auth/profile.html', {
        'card'    : my_card,
        'bank_url': bank_url,
    })



@login_required
def change_password_view(request):
    if request.method == 'POST':
        user = request.user
        old  = request.POST.get('old_password')
        new1 = request.POST.get('new_password')
        new2 = request.POST.get('new_password2')

        if not user.check_password(old):
            messages.error(request, "Eski parol noto'g'ri!")
        elif new1 != new2:
            messages.error(request, "Yangi parollar mos kelmadi!")
        elif len(new1) < 8:
            messages.error(request, "Parol kamida 8 ta belgi bo'lishi kerak!")
        else:
            user.set_password(new1)
            user.save()
            login(request, user)
            _log(user, 'password_change', request=request)
            messages.success(request, "Parol muvaffaqiyatli o'zgartirildi! ✅")
            return redirect('profile')

    return render(request, 'auth/change_password.html')



def admin_dashboard(request):
    if not request.user.is_authenticated or not request.user.is_staff:
        return redirect('login')

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'create_user':
            username    = request.POST.get('username')
            password    = request.POST.get('password')
            card_number = request.POST.get('card_number', '').strip()
            if CustomUser.objects.filter(username=username).exists():
                messages.error(request, "Bu username band!")
            elif card_number and Card.objects.filter(card_number=card_number).exists():
                messages.error(request, "Bu karta raqami band!")
            else:
                u = CustomUser.objects.create_user(username=username, password=password)
                if card_number:
                    Card.objects.create(
                        user=u, card_number=card_number, balance=0, pin_code='0000'
                    )
                messages.success(request, "Mijoz qo'shildi!")

        elif action == 'update_balance':
            card = Card.objects.get(id=request.POST.get('card_id'))
            card.balance = Decimal(request.POST.get('balance', 0))
            card.save()
            messages.success(request, "Balans o'zgardi!")

        elif action == 'delete_user':
            CustomUser.objects.filter(id=request.POST.get('user_id')).delete()
            messages.warning(request, "Foydalanuvchi o'chirildi.")

        elif action == 'change_role':
            user_id  = request.POST.get('user_id')
            new_role = request.POST.get('role')
            if new_role in ('user', 'seller', 'admin'):
                u = CustomUser.objects.get(id=user_id)
                u.role = new_role
                if new_role == 'admin':
                    u.is_staff = True  
                else:
                    u.is_staff = False
                u.save()
                messages.success(request, f"{u.username} roli → {new_role} qilindi!")
            return redirect('admin_dashboard')

        return redirect('admin_dashboard')

    context = {
        'cards'       : Card.objects.select_related('user').all(),
        'user_count'  : CustomUser.objects.count(),
        'total_money' : Card.objects.aggregate(Sum('balance'))['balance__sum'] or 0,
        'transactions': Transaction.objects.select_related('from_card', 'to_card').order_by('-date')[:50],
    }
    return render(request, 'auth/admin_dashboard.html', context)
@seller_required
def seller_dashboard(request):
    user = request.user


    seller_card = user.cards.first()


    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'transfer':
            if not seller_card:
                messages.error(request, "Kartangiz yo'q! Avval karta qo'shing.")
                return redirect('seller-dashboard')

            try:
                target_num = request.POST.get('target', '').strip()
                amount     = Decimal(request.POST.get('amount', '0'))
                to_card    = Card.objects.filter(card_number=target_num).first()

                if not to_card:
                    messages.error(request, "Karta topilmadi!")
                elif to_card == seller_card:
                    messages.error(request, "O'z kartangizga o'tkazma qilib bo'lmaydi!")
                elif amount <= 0:
                    messages.error(request, "Noto'g'ri summa!")
                elif seller_card.balance < amount:
                    messages.error(
                        request,
                        f"Mablag' yetarli emas! "
                        f"Kartada: {seller_card.balance:,.0f} UZS, "
                        f"Kerak: {amount:,.0f} UZS"
                    )
                else:
                    seller_card.balance -= amount
                    to_card.balance     += amount
                    seller_card.save()
                    to_card.save()
                    Transaction.objects.create(
                        from_card=seller_card,
                        to_card=to_card,
                        amount=amount,
                        type='transfer'
                    )
                    _log(
                        request.user, 'transfer',
                        f"{amount:,.0f} UZS → {target_num}", request
                    )
                    messages.success(
                        request,
                        f"✅ {amount:,.0f} UZS — {target_num} ga o'tkazildi!"
                    )
            except Exception:
                messages.error(request, "Noto'g'ri ma'lumot kiritildi!")

            return redirect('seller-dashboard')


    seller_orders_qs = Order.objects.filter(
        items__product__seller=user
    ).distinct().select_related('user').prefetch_related('items__product')


    total_orders     = seller_orders_qs.count()
    pending_orders   = seller_orders_qs.filter(status__in=['pending', 'processing']).count()
    delivered_orders = seller_orders_qs.filter(status='delivered').count()
    cancelled_orders = seller_orders_qs.filter(status='cancelled').count()


    from django.db.models import Sum, F
    total_revenue = OrderItem.objects.filter(
        product__seller=user,
        order__status='delivered'
    ).aggregate(
        total=Sum(F('price') * F('quantity'))
    )['total'] or 0


    seller_transactions = []
    if seller_card:
        seller_transactions = Transaction.objects.filter(
            Q(to_card=seller_card) | Q(from_card=seller_card)
        ).select_related(
            'from_card__user', 'to_card__user'
        ).order_by('-date')[:20]


    recent_orders  = seller_orders_qs.order_by('-created_at')[:10]
    products_count = user.products.filter(is_active=True).count()

    context = {
        'seller_card'        : seller_card,
        'total_orders'       : total_orders,
        'pending_orders'     : pending_orders,
        'delivered_orders'   : delivered_orders,
        'cancelled_orders'   : cancelled_orders,
        'total_revenue'      : total_revenue,
        'seller_transactions': seller_transactions,
        'recent_orders'      : recent_orders,
        'products_count'     : products_count,
        'today'              : timezone.localdate().strftime('%d.m.Y'),
    }
    return render(request, 'auth/seller_dashboard.html', context)

