from django.db import models
from django.contrib.auth.models import User
from django.core.validators import FileExtensionValidator

class ReconciliationSession(models.Model):
    STATUS_CHOICES = [
        ('uploaded', 'Files Uploaded'),
        ('columns_selected', 'Columns Selected'),
        ('processing', 'Processing'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]
    
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    name = models.CharField(max_length=100, default="New Reconciliation")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='uploaded')
    notes = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} - {self.get_status_display()}"

class BankStatement(models.Model):
    session = models.ForeignKey(ReconciliationSession, related_name='bank_statements', on_delete=models.CASCADE)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    file = models.FileField(
        upload_to='bank_statements/%Y/%m/%d/',
        validators=[FileExtensionValidator(allowed_extensions=['xlsx', 'xls', 'csv'])]
    )
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    total_amount = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    columns = models.JSONField(null=True, blank=True)  # Stores detected columns

    def __str__(self):
        return f"Bank Statement {self.id} for {self.session}"

class GeneralLedger(models.Model):
    session = models.ForeignKey(ReconciliationSession, related_name='general_ledgers', on_delete=models.CASCADE)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    file = models.FileField(
        upload_to='general_ledgers/%Y/%m/%d/',
        validators=[FileExtensionValidator(allowed_extensions=['xlsx', 'xls', 'csv'])]
    )
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    total_amount = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    columns = models.JSONField(null=True, blank=True)  # Stores detected columns

    def __str__(self):
        return f"General Ledger {self.id} for {self.session}"

class ReconciliationResult(models.Model):
    session = models.OneToOneField(ReconciliationSession, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    result_file = models.FileField(upload_to='reconciliation_results/%Y/%m/%d/')
    report_file = models.FileField(upload_to='reconciliation_reports/%Y/%m/%d/', null=True, blank=True)
    
    # Statistics
    total_bs_records = models.IntegerField(default=0)
    total_gl_records = models.IntegerField(default=0)
    perfect_matches = models.IntegerField(default=0)
    partial_matches = models.IntegerField(default=0)
    unmatched_bs = models.IntegerField(default=0)
    unmatched_gl = models.IntegerField(default=0)
    
    # Matching configuration
    match_config = models.JSONField()  # Stores matching rules used
    
    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Results for {self.session}"