from django.urls import path
from . import views

urlpatterns = [
    # Authentication
    path('signup/', views.signup, name='signup'),
    
    # Reconciliation Workflow
    path('', views.upload_files, name='upload_files'),
    path('select-columns/', views.select_columns, name='select_columns'),
    path('process-reconciliation/', views.process_reconciliation, name='process_reconciliation'),
    path('results/<int:result_id>/', views.view_result, name='view_result'),
    
    # History & Management
    path('history/', views.history, name='history'),  # This is the correct name
    path('session/<int:session_id>/', views.session_detail, name='session_detail'),
    
    # File Operations
    path('reset-files/', views.reset_files, name='reset_files'),
    path('remove-file/', views.remove_file, name='remove_file'),
]