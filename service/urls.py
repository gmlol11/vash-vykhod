from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from curator.dashboard import dashboard, shows

admin.site.site_header = "Ваш выход · Администрирование"
admin.site.site_title = "Ваш выход"
admin.site.index_title = "Управление доступом"
admin.site.site_url = "/desk/"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("desk/login/", LoginView.as_view(template_name="login.html")),
    path("desk/logout/", LogoutView.as_view()),
    path("desk/", dashboard),
    path("desk/shows/", shows),
]

from curator.ticketland import sync_view

urlpatterns += [path("desk/sync/", sync_view)]

from curator.catalog import catalog

urlpatterns += [
    path("desk/catalog/", catalog),
    path("desk/catalog/export/", catalog, {"export": True}),
]

from curator.card import card

urlpatterns += [path("desk/catalog/<str:pid>/", card)]

from curator.matrix import matrix

urlpatterns += [path("desk/matrix/", matrix)]

from curator.editor import editor, guide, save_article
from curator.articles import generate
from curator.library import library

urlpatterns += [path("desk/articles/", library), path("desk/prep/<str:pid>/", editor)]
urlpatterns += [path("desk/prep/<str:pid>/generate/", generate),
                path("desk/prep/<str:pid>/guide/", guide),
                path("desk/prep/<str:pid>/save-article/", save_article)]
from curator.publication import play_preparation, prep_api, public_page, release_view

urlpatterns += [
    path("desk/prep/<str:pid>/publish/", release_view),
    path("api/shows/<int:show_id>/prep/", prep_api),
    path("visit/<int:show_id>/", public_page),
    path("api/plays/<str:pid>/prep/", play_preparation, {"api": True}),
    path("visit/play/<str:pid>/", play_preparation),
]
from curator.profile import profile_api, viewer, works

urlpatterns += [
    path("", viewer),
    path("api/profile/", profile_api),
    path("api/works/", works),
]

from curator.ranking import afisha, recommendations

urlpatterns += [path("api/recommendations/", recommendations)]
urlpatterns += [path("api/afisha/", afisha)]

from curator.program import program_api

urlpatterns += [path("api/program/", program_api)]

from curator.replay import panel

urlpatterns += [path("desk/recommendations/", panel)]

from curator.card import update_cast

urlpatterns += [path("desk/catalog/<str:pid>/cast/", update_cast)]
