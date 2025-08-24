import os
import pandas as pd
import json
from datetime import datetime
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, JsonResponse, Http404
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import login
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.views.decorators.csrf import csrf_exempt
from .models import ReconciliationSession, BankStatement, GeneralLedger, ReconciliationResult
import logging
from django.db import transaction  # Add this for atomic transactions
from django.urls import reverse 


# ======================
# Authentication Views
# ======================




def signup(request):
    """Handle user registration"""
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('upload_files')
        return render(request, 'home/signup.html', {'form': form, 'error': 'Invalid form submission'})
    return render(request, 'home/signup.html', {'form': UserCreationForm()})

# ======================
# Core Reconciliation Workflow
# ======================

# Configure logging
logger = logging.getLogger(__name__)

@login_required
def upload_files(request):
    if request.method == 'POST':
        try:
            bs_file = request.FILES['bs_file']  # No .get() - we want KeyError if missing
            gl_file = request.FILES['gl_file']
            
            # Validate file types
            valid_extensions = ('.xlsx', '.xls', '.csv')
            if not (bs_file.name.lower().endswith(valid_extensions) and 
                   gl_file.name.lower().endswith(valid_extensions)):
                raise ValueError("Only Excel (.xlsx, .xls) or CSV files allowed")

            # Debug info
            logger.info(f"Processing files: {bs_file.name}, {gl_file.name}")

            # Atomic transaction for database safety
            with transaction.atomic():
                session = ReconciliationSession.objects.create(
                    user=request.user,
                    name=f"Recon-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
                )
                
                fs = FileSystemStorage()
                bs_path = fs.save(f'bank_statements/{session.id}_{bs_file.name}', bs_file)
                gl_path = fs.save(f'general_ledgers/{session.id}_{gl_file.name}', gl_file)
                
                BankStatement.objects.create(session=session, file=bs_path)
                GeneralLedger.objects.create(session=session, file=gl_path)

            request.session['current_session'] = session.id
            return redirect(reverse('select_columns'))
            
        except KeyError:
            error = "Missing required files: bank statement and general ledger"
        except ValueError as e:
            error = str(e)
        except Exception as e:
            error = f"Processing error: {str(e)}"
            logger.exception("Upload failed")  # Now properly defined
            
        return render(request, 'home/upload_content.html', {
            'error': error,
            'bs_file_name': request.FILES.get('bs_file', '').name,
            'gl_file_name': request.FILES.get('gl_file', '').name
        })
    
    return render(request, 'home/upload_content.html')


@login_required
def select_columns(request):
    """Handle column selection for reconciliation"""
    session_id = request.session.get('current_session')
    if not session_id:
        return redirect('upload_files')
    
    try:
        session = ReconciliationSession.objects.get(id=session_id, user=request.user)
        bs = session.bank_statements.first()
        gl = session.general_ledgers.first()

        if not all([bs, gl, os.path.exists(bs.file.path), os.path.exists(gl.file.path)]):
            raise FileNotFoundError("Uploaded files missing or corrupted")

        if request.method == 'POST':
            bs_columns = request.POST.getlist('bs_columns', [])
            gl_columns = request.POST.getlist('gl_columns', [])
            
            if not bs_columns or not gl_columns:
                raise ValueError("Select at least one matching column from each file")

            request.session['match_config'] = {
                'bs_columns': bs_columns,
                'gl_columns': gl_columns,
                'amount_tolerance': min(1.0, max(0.0, float(request.POST.get('amount_tolerance', 0.01)))),  # Fixed
                'date_tolerance': min(30, max(0, int(request.POST.get('date_tolerance', 2))))  # Fixed
            }
            return redirect('process_reconciliation')

        # Read files with proper Excel engine
        if bs.file.name.endswith('.xlsx'):
            bs_df = pd.read_excel(bs.file.path, engine='openpyxl')
        elif bs.file.name.endswith('.xls'):
            bs_df = pd.read_excel(bs.file.path, engine='xlrd')
        else:
            bs_df = pd.read_csv(bs.file.path)

        if gl.file.name.endswith('.xlsx'):
            gl_df = pd.read_excel(gl.file.path, engine='openpyxl')
        elif gl.file.name.endswith('.xls'):
            gl_df = pd.read_excel(gl.file.path, engine='xlrd')
        else:
            gl_df = pd.read_csv(gl.file.path)

        return render(request, 'home/select_columns.html', {
            'bs_columns': [col for col in bs_df.columns if pd.api.types.is_numeric_dtype(bs_df[col]) or 
                          pd.api.types.is_datetime64_any_dtype(bs_df[col])],
            'gl_columns': [col for col in gl_df.columns if pd.api.types.is_numeric_dtype(gl_df[col]) or 
                          pd.api.types.is_datetime64_any_dtype(gl_df[col])],
            'session': session,
            'file_info': {
                'bs_name': bs.file.name.split('/')[-1],
                'gl_name': gl.file.name.split('/')[-1],
                'bs_size': f"{os.path.getsize(bs.file.path)/1024:.1f} KB",
                'gl_size': f"{os.path.getsize(gl.file.path)/1024:.1f} KB"
            }
        })

    except Exception as e:
        logger.error(f"Session {session_id} error: {str(e)}")
        if 'session' in locals():
            session.status = 'failed'
            session.notes = str(e)
            session.save()
        return render(request, 'home/error.html', {
            'error': str(e),
            'retry_url': reverse('upload_files')
        })

@login_required
def process_reconciliation(request):
    """Execute the reconciliation process"""
    session = get_object_or_404(
        ReconciliationSession,
        id=request.session.get('current_session'),
        user=request.user
    )

    try:
        config = request.session.get('match_config')
        if not config:
            raise ValueError("Matching configuration not found")

        bs = session.bank_statements.first()
        gl = session.general_ledgers.first()

        # Load data
        bs_df = pd.read_excel(bs.file.path) if bs.file.name.endswith('.xlsx') else pd.read_csv(bs.file.path)
        gl_df = pd.read_excel(gl.file.path) if gl.file.name.endswith('.xlsx') else pd.read_csv(gl.file.path)

        # Perform reconciliation
        merged_df = perform_reconciliation(bs_df, gl_df, config)

        # Save results
        output_dir = os.path.join(settings.MEDIA_ROOT, 'reconciliation_results')
        os.makedirs(output_dir, exist_ok=True)
        output_filename = f"result_{session.id}.csv"
        output_path = os.path.join(output_dir, output_filename)
        merged_df.to_csv(output_path, index=False)

        # Create result record
        result = ReconciliationResult.objects.create(
            session=session,
            result_file=f'reconciliation_results/{output_filename}',
            total_bs_records=len(bs_df),
            total_gl_records=len(gl_df),
            perfect_matches=len(merged_df[merged_df['_merge'] == 'both']),
            unmatched_bs=len(merged_df[merged_df['_merge'] == 'left_only']),
            unmatched_gl=len(merged_df[merged_df['_merge'] == 'right_only']),
            match_config=config
        )

        session.status = 'completed'
        session.save()

        return render(request, 'home/results.html', {
            'result': result,
            'preview': merged_df.head(50).to_html(classes='table table-striped')
        })

    except Exception as e:
        session.status = 'failed'
        session.notes = str(e)
        session.save()
        return render(request, 'home/error.html', {'error': str(e)})

# ======================
# Results & History Views
# ======================
@login_required
def view_result(request, result_id):
    """View detailed reconciliation result"""
    result = get_object_or_404(
        ReconciliationResult,
        id=result_id,
        session__user=request.user
    )
    return render(request, 'home/view_result.html', {'result': result})

@login_required
def history(request):
    """Display reconciliation history"""
    sessions = ReconciliationSession.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'home/history.html', {'sessions': sessions})

@login_required
def session_detail(request, session_id):
    """Show details of a specific reconciliation session"""
    session = get_object_or_404(
        ReconciliationSession,
        id=session_id,
        user=request.user
    )
    results = session.reconciliationresult_set.all()
    return render(request, 'home/session_detail.html', {
        'session': session,
        'results': results
    })

# ======================
# API Endpoints
# ======================
@login_required
def get_columns_api(request):
    """API endpoint to get column names"""
    try:
        session = get_object_or_404(
            ReconciliationSession,
            id=request.session.get('current_session'),
            user=request.user
        )
        
        bs = session.bank_statements.first()
        gl = session.general_ledgers.first()

        bs_df = pd.read_excel(bs.file.path) if bs.file.name.endswith('.xlsx') else pd.read_csv(bs.file.path)
        gl_df = pd.read_excel(gl.file.path) if gl.file.name.endswith('.xlsx') else pd.read_csv(gl.file.path)

        return JsonResponse({
            'bs_columns': list(bs_df.columns),
            'gl_columns': list(gl_df.columns),
            'status': 'success'
        })
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)

@login_required
def check_status_api(request, session_id):
    """API endpoint to check reconciliation status"""
    session = get_object_or_404(
        ReconciliationSession,
        id=session_id,
        user=request.user
    )
    return JsonResponse({
        'status': session.status,
        'progress': 100 if session.status == 'completed' else 0,
        'message': session.notes or ''
    })

# ======================
# Utility Functions
# ======================
def perform_reconciliation(bs_df, gl_df, config):
    """Core reconciliation logic"""
    # Normalize column names
    bs_df = bs_df.rename(columns={col: f"bs_{col}" for col in bs_df.columns})
    gl_df = gl_df.rename(columns={col: f"gl_{col}" for col in gl_df.columns})
    
    # Perform merge with outer join to see all records
    merged_df = pd.merge(
        bs_df,
        gl_df,
        left_on=config['bs_columns'],
        right_on=config['gl_columns'],
        how='outer',
        indicator=True
    )
    
    return merged_df

# ======================
# File Operations
# ======================
@csrf_exempt
@login_required
def reset_files(request):
    """Reset current session files"""
    if request.method == 'POST':
        try:
            session_id = request.session.get('current_session')
            if session_id:
                ReconciliationSession.objects.filter(id=session_id, user=request.user).delete()
            request.session.pop('current_session', None)
            request.session.pop('match_config', None)
            return JsonResponse({'status': 'success'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    return JsonResponse({'status': 'error'}, status=405)

@csrf_exempt
@login_required
def remove_file(request):
    """Remove uploaded file"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            file_path = data.get('file_path')
            
            if file_path and os.path.exists(file_path):
                os.remove(file_path)
                return JsonResponse({'status': 'success'})
            return JsonResponse({'status': 'error', 'message': 'File not found'}, status=404)
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    return JsonResponse({'status': 'error'}, status=405)