from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("investor/", views.investor_dashboard, name="investor_dashboard"),
    path("landowner/", views.landowner_dashboard, name="landowner_dashboard"),
    path("browse/", views.browse, name="browse"),
    path("browse/api/", views.browse_api, name="browse_api"),
    path("chat/", views.chat, name="chat"),
    path("discover/", views.wizard, name="wizard"),
    path("assets/create/", views.create_asset, name="create_asset"),
    path("assets/mine/", views.list_assets, name="list_assets"),
    path("assets/<int:pk>/", views.asset_detail, name="asset_detail"),
    path("assets/<int:pk>/manage/", views.manage_listing, name="manage_listing"),
    path("assets/<int:pk>/book-visit/", views.book_site_visit, name="book_site_visit"),
    path(
        "assets/<int:pk>/milestones/<int:milestone_pk>/pay/",
        views.pay_milestone,
        name="pay_milestone",
    ),
    path(
        "assets/<int:pk>/milestones/<int:milestone_pk>/release/",
        views.release_milestone,
        name="release_milestone",
    ),
    path("visits/", views.site_visits, name="site_visits"),
    path("visits/<int:pk>/schedule/", views.schedule_visit, name="schedule_visit"),
    path("messages/", views.messages_inbox, name="messages_inbox"),
    path("messages/<int:thread_pk>/", views.message_thread, name="message_thread"),
    path(
        "messages/start/<int:asset_pk>/",
        views.start_conversation,
        name="start_conversation",
    ),
]
