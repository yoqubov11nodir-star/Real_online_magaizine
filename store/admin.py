from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import (
    CustomUser, Category, Product, Comment,
    Cart, CartItem, Order, OrderItem, ProductLike, RecentlyViewed
)


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display  = ('username', 'email', 'first_name', 'last_name', 'role', 'is_staff')
    list_filter   = ('role', 'is_staff', 'is_active')
    list_editable = ('role',)        
    search_fields = ('username', 'email', 'first_name', 'last_name')

    actions = ['make_user', 'make_seller', 'make_admin']

    def make_user(self, request, queryset):
        queryset.update(role='user', is_staff=False)
        self.message_user(request, f"{queryset.count()} ta foydalanuvchi → 👤 User qilindi.")
    make_user.short_description = "👤 User qilish"

    def make_seller(self, request, queryset):
        queryset.update(role='seller', is_staff=False)
        self.message_user(request, f"{queryset.count()} ta foydalanuvchi → 🏪 Seller qilindi.")
    make_seller.short_description = "🏪 Seller qilish"

    def make_admin(self, request, queryset):
        queryset.update(role='admin', is_staff=True)
        self.message_user(request, f"{queryset.count()} ta foydalanuvchi → 👑 Admin qilindi.")
    make_admin.short_description = "👑 Admin qilish"

    fieldsets = UserAdmin.fieldsets + (
        ("Qo'shimcha", {
            'fields': ('phone', 'avatar', 'bio', 'role')  
        }),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Qo'shimcha", {
            'fields': ('phone', 'role')
        }),
    )


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'created_at')
    prepopulated_fields = {'slug': ('name',)}


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('product_name', 'price', 'quantity')


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display  = ('name', 'category', 'price', 'stock', 'is_active', 'created_at')
    list_filter   = ('is_active', 'category')
    search_fields = ('name', 'description')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ('user', 'product', 'rating', 'created_at')
    list_filter  = ('rating',)


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ('user', 'updated_at')
    inlines = [CartItemInline]


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'status', 'total_price', 'created_at')
    list_filter  = ('status',)
    inlines = [OrderItemInline]


admin.site.register(ProductLike)
admin.site.register(RecentlyViewed)