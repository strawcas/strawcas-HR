from email.message import EmailMessage

BRAND = "Strawcas HR"
SUBJECT = f"We received your {BRAND} demo request"
TITLE = "Demo request received"
THANK_YOU = f"Thank you for requesting a {BRAND} demo."
FOLLOW_UP = "We will contact you at this address about the demo."
FOOTER = f"You received this confirmation because a {BRAND} demo was requested using this address."

HTML = f"""\
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{SUBJECT}</title>
</head>
<body style="margin:0;padding:0;background-color:#F7F3E8;color:#302E2A;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="#F7F3E8">
    <tr>
      <td align="center" style="padding:32px 12px;">
        <!--[if mso]><table role="presentation" width="560" cellspacing="0"
          cellpadding="0"><tr><td><![endif]-->
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0"
          bgcolor="#FFFDF8" style="max-width:560px;border:1px solid #E6DDD0;
          border-top:4px solid #E9C46A;border-radius:12px;color:#302E2A;">
          <tr>
            <td style="padding:21px 28px;border-bottom:1px solid #E6DDD0;
              font-family:Georgia,serif;font-size:23px;line-height:30px;font-weight:bold;">
              {BRAND}
            </td>
          </tr>
          <tr>
            <td style="padding:30px 28px 32px;font-family:Arial,sans-serif;
              font-size:16px;line-height:25px;">
              <h1 style="margin:0 0 16px;font-family:Georgia,serif;
                font-size:30px;line-height:36px;font-weight:normal;">{TITLE}</h1>
              <p style="margin:0 0 8px;">{THANK_YOU}</p>
              <p style="margin:0;">{FOLLOW_UP}</p>
            </td>
          </tr>
          <tr>
            <td bgcolor="#F7F3E8" style="padding:17px 28px;border-top:1px solid #E6DDD0;
              border-radius:0 0 12px 12px;color:#6C665B;font-family:Arial,sans-serif;
              font-size:13px;line-height:20px;">
              {FOOTER}
            </td>
          </tr>
        </table>
        <!--[if mso]></td></tr></table><![endif]-->
      </td>
    </tr>
  </table>
</body>
</html>
"""


def confirmation_email(sender: str, recipient: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = SUBJECT
    message.set_content(f"{BRAND}\n\n{TITLE}\n\n{THANK_YOU}\n{FOLLOW_UP}\n\n{FOOTER}")
    message.add_alternative(HTML, subtype="html")
    return message
