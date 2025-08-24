from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.auth import views as auth_views
from home import views as home_views  # for custom signup view

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('home.urls')),  # your app URLs

    # ✅ Auth routes
    path('accounts/login/', auth_views.LoginView.as_view(template_name='registration/login.html'), name='login'),
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('signup/', home_views.signup, name='signup'),  # optional signup view
]

# ✅ Static/media files for dev
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
