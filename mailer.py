import smtplib
from email.message import EmailMessage
from email.utils import formataddr

from config import CONFIG


def send_newsletter(html: str, issue_label: str, subscribers: list[dict]) -> None:
    gmail_address = CONFIG["gmail_address"]
    gmail_password = CONFIG["gmail_app_password"]
    subject = f"{CONFIG['newsletter_name']} | {issue_label}"

    if not gmail_address or not gmail_password:
        raise RuntimeError("Set GMAIL_ADDRESS and GMAIL_APP_PASSWORD before sending email.")

    recipients = sorted({CONFIG["your_email"]} | {subscriber["email"] for subscriber in subscribers})
    print(f"Sending newsletter to {len(recipients)} recipient(s)...")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(gmail_address, gmail_password)

        for recipient in recipients:
            message = EmailMessage()
            message["Subject"] = subject
            message["From"] = formataddr((CONFIG["newsletter_name"], gmail_address))
            message["To"] = recipient
            message["Reply-To"] = CONFIG["reply_to_email"]
            message["List-Unsubscribe"] = f"<mailto:{CONFIG['reply_to_email']}?subject=unsubscribe>"
            message.set_content(
                "This newsletter contains HTML content. If you cannot view it, reply to this email for the plain-text edition."
            )
            message.add_alternative(html, subtype="html")

            server.send_message(message)
            print(f"  -> sent to {recipient}")

    print(f"Newsletter delivered to {len(recipients)} recipient(s)")
