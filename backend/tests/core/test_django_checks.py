from django.core.management import call_command


def test_django_system_checks_pass_with_no_warnings():
    """Runs `manage.py check` inside the test suite so misconfiguration fails CI early."""
    call_command("check", fail_level="WARNING")
