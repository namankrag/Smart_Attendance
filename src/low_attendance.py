"""Low-attendance warning email. No Streamlit here: the API image does not have it."""

from html import escape

EXPECTED_PCT = 75
SEE_PCT = 85  # below this a student may not sit the Semester End Examination


def classes_needed_for_target(present: int, total: int, target_percent: int) -> int:
    """Minimum consecutive attended classes needed to reach a target rate."""
    if total <= 0:
        return 1
    deficit = target_percent * total - 100 * present
    if deficit <= 0:
        return 0
    denominator = 100 - target_percent
    return (deficit + denominator - 1) // denominator


def low_attendance_email(
    name: str, course: str, code: str, present: int, total: int, pct: float
) -> dict:
    """Subject, plain text and HTML of the warning for one student."""

    def goal(target: int) -> tuple[str, str]:
        needed = classes_needed_for_target(present, total, target)
        if not needed:
            return f"To stay at {target}%: ", "you have reached this mark. Keep attending."
        noun = "class" if needed == 1 else f"{needed} classes"
        return f"To reach {target}%: ", f"attend the next {noun} without missing any."

    see_rule = (
        f"If your attendance stays below {SEE_PCT}%, you will not be eligible to attend the "
        "Semester End Examination (SEE) for this subject."
    )
    closing = "If you think this record is wrong, please talk to your teacher as soon as possible."
    subject = f'"{course}" ({code})'
    figures = f"{pct:g}% ({present} of {total} classes)"
    goals = [goal(EXPECTED_PCT), goal(SEE_PCT)]

    text = "\n\n".join(
        [
            "WARNING: LOW ATTENDANCE",
            f"Dear {name},",
            f"Your attendance in {subject} is {figures}. This is below the required level.",
            *(lead + rest for lead, rest in goals),
            f"IMPORTANT: {see_rule}",
            closing,
            "SmartClass attendance\nThis is an automatic message.",
        ]
    )

    # Mail apps drop <style> blocks and modern layout, so: tables and inline styles.
    # Names are typed in by users, so they are escaped.
    p = '<p style="margin:0 0 16px;font-size:16px;line-height:24px;color:#1f2933">'
    goals_html = "".join(f"{p}<strong>{lead}</strong>{rest}</p>" for lead, rest in goals)
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Low attendance warning</title>
</head>
<body style="margin:0;padding:0;background:#f3f4f6">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#f3f4f6">
<tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#ffffff"
 style="max-width:560px;border:1px solid #d9dde3;font-family:Arial,Helvetica,sans-serif">
<tr><td bgcolor="#a61b1b" style="padding:20px 28px;color:#ffffff">
<div style="font-size:14px;line-height:20px">SmartClass attendance</div>
<div style="font-size:22px;line-height:30px;font-weight:bold">Warning: low attendance</div>
</td></tr>
<tr><td style="padding:28px 28px 12px">
{p}Dear {escape(name)},</p>
{p}Your attendance in <strong>{escape(subject)}</strong> is below the required level.</p>
<p style="margin:0;font-size:40px;line-height:46px;font-weight:bold;color:#a61b1b">{pct:g}%</p>
<p style="margin:0 0 24px;font-size:16px;line-height:24px;color:#52606d">\
{present} of {total} classes attended</p>
{goals_html}
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#fdecea"
 style="margin:8px 0 24px;border:1px solid #a61b1b">
<tr><td style="padding:16px;font-size:16px;line-height:24px;color:#7a1212">
<strong>Important:</strong> {see_rule}
</td></tr>
</table>
{p}{closing}</p>
</td></tr>
<tr><td style="padding:16px 28px;border-top:1px solid #d9dde3;font-size:13px;line-height:20px;\
color:#52606d">This is an automatic message from SmartClass.</td></tr>
</table>
</td></tr>
</table>
</body>
</html>
"""
    return {"subject": f"Warning: Low attendance in {subject}", "text": text, "html": html}
