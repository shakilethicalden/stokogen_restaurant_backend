from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("users_auth.urls")),
    path("api/", include("branches.urls")),
    path("api/", include("menu_management.urls")),
    path("api/", include("staff_management.urls")),
    path("api/", include("order_management.urls")),
    path("api/", include("inventory_purchasing_management.urls")),
    path("api/", include("kitchen_management.urls")),
    path("api/", include("reports.urls")),
    path("api/", include("billing.urls")),
]

if settings.API_DOCS_PUBLIC:
    from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

    import users_auth.schema  # noqa: F401  registers the JWT scheme

    urlpatterns += [
        path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
        path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
        path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    ]

if settings.DEBUG:
    from django.views.static import serve
    from django.conf.urls.static import static

    urlpatterns += [
        re_path(r'^static/(?P<path>.*)$', serve, {'document_root': settings.STATIC_ROOT}),
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
        *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
    ]
