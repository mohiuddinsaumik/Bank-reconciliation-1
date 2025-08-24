document.getElementById('reconcile-reminder-btn')?.addEventListener('click', function () {
    alert("If you log in, you can access your reconciliation history later!");
    if (confirm("Would you like to log in now?")) {
        window.location.href = "/accounts/login/?next=" + window.location.pathname;
    }
});
