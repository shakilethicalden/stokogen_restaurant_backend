from django.db import models
import uuid
from django.utils.text import slugify


def generate_unique_slug(instance, source_field, slug_field="slug", scoped_fields=()):
    base_slug = slugify(getattr(instance, source_field, "") or "")
    if not base_slug:
        base_slug = "item"

    model_class = instance.__class__
    slug = base_slug
    counter = 1
    filters = {slug_field: slug}
    for field in scoped_fields:
        filters[field] = getattr(instance, field)

    queryset = model_class.objects.filter(**filters)
    if instance.pk:
        queryset = queryset.exclude(pk=instance.pk)

    while queryset.exists():
        counter += 1
        slug = f"{base_slug}-{counter}"
        filters[slug_field] = slug
        queryset = model_class.objects.filter(**filters)
        if instance.pk:
            queryset = queryset.exclude(pk=instance.pk)

    return slug

class TimeStampedModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_deleted = models.BooleanField(default=False)   

    class Meta:
        abstract = True

class MenuCategory(TimeStampedModel):
    branch = models.ForeignKey(
        'branches.BranchModel', on_delete=models.CASCADE, related_name='menu_categories'
    )
    name = models.CharField(max_length=100)
    slug = models.SlugField(blank=True)
    image = models.ImageField(upload_to='menu/categories/', null=True, blank=True)
    description = models.TextField(blank=True)

    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    # Time-based category (Breakfast, Lunch)
    available_from = models.TimeField(null=True, blank=True)
    available_to = models.TimeField(null=True, blank=True)

    class Meta:
        unique_together = ('branch', 'slug')
        ordering = ['sort_order', 'name']

    def __str__(self):
        return f"{self.name} ({self.branch})"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, "name", scoped_fields=("branch",))
        super().save(*args, **kwargs)


class MenuItem(TimeStampedModel):
    category = models.ForeignKey(
        'MenuCategory', on_delete=models.CASCADE, related_name='items'
    )
    name = models.CharField(max_length=150)
    slug = models.SlugField(blank=True)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to='menu/items/', null=True, blank=True)
    preparation_time = models.PositiveIntegerField(help_text="Minutes")
    # Unique per business among items that are not deleted; checked by the serializer.
    sku = models.CharField(max_length=50)
  
    sort_order = models.PositiveIntegerField(default=0)
    is_available = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    is_featured = models.BooleanField(default=False)

    # Time-based availability (per item)
    available_from = models.TimeField(null=True, blank=True)
    available_to = models.TimeField(null=True, blank=True)

    class Meta:
        unique_together = ('category', 'slug')
        ordering = ['sort_order', 'name']

    def __str__(self):
        return f"{self.name}"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, "name", scoped_fields=("category",))
        super().save(*args, **kwargs)


class MenuItemVariant(TimeStampedModel):
    food_item = models.ForeignKey(
        'MenuItem', on_delete=models.CASCADE, related_name='variants'
    )
    name = models.CharField(max_length=100)
    # Unique per business among variants that are not deleted; checked by the serializer.
    sku = models.CharField(max_length=50)
    base_price = models.DecimalField(max_digits=10, decimal_places=2)
    discount_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    is_available = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=('food_item', 'name'), condition=models.Q(is_deleted=False), name='unique_active_variant_name',
            ),
        ]
        ordering = ['sort_order', 'created_at', 'id']

    @property
    def final_price(self):
        return self.discount_price if self.discount_price else self.base_price

    def __str__(self):
        return f"{self.food_item.name} - {self.name}"


class MenuItemAddon(TimeStampedModel):
    food_item = models.ForeignKey(
        'MenuItem', on_delete=models.CASCADE, related_name='addons'
    )
    name = models.CharField(max_length=100)       # Extra Cheese
    price = models.DecimalField(max_digits=8, decimal_places=2)
    max_quantity = models.PositiveIntegerField(default=3)
    is_available = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=('food_item', 'name'), condition=models.Q(is_deleted=False), name='unique_active_addon_name',
            ),
        ]
        ordering = ['sort_order', 'created_at', 'id']

    def __str__(self):
        return f"{self.name} (+{self.price})"


class ModifierGroup(TimeStampedModel):
    food_item = models.ForeignKey(
        'MenuItem', on_delete=models.CASCADE, related_name='modifier_groups'
    )
    name = models.CharField(max_length=100)
    is_required = models.BooleanField(default=False)
    min_select = models.PositiveIntegerField(default=0)
    max_select = models.PositiveIntegerField(default=1)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=('food_item', 'name'), condition=models.Q(is_deleted=False), name='unique_active_modifier_group_name',
            ),
        ]
        ordering = ['sort_order', 'created_at', 'id']

    def __str__(self):
        return f"{self.food_item.name} - {self.name}"


class ModifierOption(TimeStampedModel):
    group = models.ForeignKey(
        ModifierGroup, on_delete=models.CASCADE, related_name='options'
    )
    name = models.CharField(max_length=100)
    extra_price = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    is_default = models.BooleanField(default=False)
    is_available = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=('group', 'name'), condition=models.Q(is_deleted=False), name='unique_active_modifier_option_name',
            ),
        ]
        ordering = ['sort_order', 'created_at', 'id']

    def __str__(self):
        return f"{self.name} (+{self.extra_price})"

class ComboMeal(TimeStampedModel):
    branch = models.ForeignKey(
        'branches.BranchModel', on_delete=models.CASCADE, related_name='combo_meals'
    )
    name = models.CharField(max_length=150)
    slug = models.SlugField(blank=True)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to='menu/combos/', null=True, blank=True)

    combo_price = models.DecimalField(max_digits=10, decimal_places=2)
    is_available = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    is_featured = models.BooleanField(default=False)

    valid_from = models.DateTimeField(null=True, blank=True)
    valid_to = models.DateTimeField(null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ('branch', 'slug')
        ordering = ['sort_order', 'name']

    def __str__(self):
        return f"{self.name}"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, "name", scoped_fields=("branch",))
        super().save(*args, **kwargs)


class ComboItem(TimeStampedModel):
    combo = models.ForeignKey(
        'ComboMeal', on_delete=models.CASCADE, related_name='items'
    )
    menu_item = models.ForeignKey('MenuItem', on_delete=models.CASCADE, related_name='combo_items')
    variant = models.ForeignKey(
        'MenuItemVariant', on_delete=models.SET_NULL, null=True, blank=True
    )
    quantity = models.PositiveIntegerField(default=1)
    is_swappable = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'created_at', 'id']

    def __str__(self):
        return f"{self.combo.name} - {self.menu_item.name}"

class Offer(TimeStampedModel):
    DISCOUNT_TYPE = (
        ('percent', 'Percentage'),
        ('flat', 'Flat Amount'),
    )

    branch = models.ForeignKey(
        'branches.BranchModel', on_delete=models.CASCADE, related_name='offers'
    )
    title = models.CharField(max_length=150)
    # Unique per business among offers that are not deleted; checked by the serializer.
    code = models.CharField(max_length=30, null=True, blank=True)

    discount_type = models.CharField(max_length=10, choices=DISCOUNT_TYPE)
    discount_value = models.DecimalField(max_digits=8, decimal_places=2)
    min_order_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=0
    )
    max_discount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )

    applies_to_items = models.ManyToManyField(
        'MenuItem', blank=True, related_name='offers'
    )
    applies_to_categories = models.ManyToManyField(
        'MenuCategory', blank=True, related_name='offers'
    )

    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['-start_at']

    def __str__(self):
        return f"{self.title}"
