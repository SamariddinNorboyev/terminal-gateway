from django.contrib import admin
from django.urls import path, re_path

from access.views import IsapiProxyView, TokenView

admin.site.site_header = admin.site.site_title = "terminal-gateway"
admin.site.index_title = "Administration"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("token", TokenView.as_view()),
    path("token/", TokenView.as_view()),
    re_path(r"^(?P<slug>[-a-zA-Z0-9_]+)/ISAPI/(?P<rest>[A-Za-z0-9_/]+)$", IsapiProxyView.as_view()),
    # event snapshots / face photos: the path the terminal gave as pictureURL or faceURL (checked in rules.py)
    re_path(r"^(?P<slug>[-a-zA-Z0-9_]+)/(?P<pic>LOCALS/pic/[A-Za-z0-9_/.@]+)$", IsapiProxyView.as_view()),
]

handler400 = "access.errors.bad_request"
handler403 = "access.errors.permission_denied"
handler404 = "access.errors.not_found"
handler500 = "access.errors.server_error"
