"""Send the autofix summary to yulia@ (used by the autofix workflow)."""
import sys, gmail
subject = sys.argv[1]
body = open(sys.argv[2]).read() if len(sys.argv) > 2 else ""
gmail.send_report(subject, body or "(нет описания)")
