from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.models import Group

from access.models import TypeGroup

# Groups are TypeGroup rows (ADR-0005): Django's own would only be confusing here.
admin.site.unregister(Group)
admin.site.unregister(get_user_model())


class TypeGroupInline(admin.TabularInline):
    model = TypeGroup
    extra = 0


@admin.register(get_user_model())
class UserAdmin(DjangoUserAdmin):
    inlines = [TypeGroupInline]
