"""Transactional email templates (plain text) and honest delivery records.

Messages go through the existing mail abstraction (``app/services/mail.py``).
Every attempt is recorded in ``email_deliveries`` with what really happened:
``sent`` (SMTP accepted it), ``development_console`` (written to the server log,
not sent), ``memory`` (tests), ``not_configured`` or ``failed``. Nothing in the
admin or the storefront claims an email was sent unless the status is ``sent``.
"""

from __future__ import annotations

from typing import Any

from flask import current_app

from ...commerce.currency import format_money
from ...extensions import db
from ...models import Customer, EmailDelivery, Order
from .. import mail

STATUS_BY_BACKEND = {
    "smtp": "sent",
    "development_console": "development_console",
    "memory": "memory",
}


def _site() -> str:
    return current_app.config["SITE_URL"]


def _brand() -> str:
    from ..settings_service import get_values

    return get_values().get("site.name") or "Think Positive Always"


def _signature() -> str:
    return f"\n\nWith warmth,\n{_brand()}\n{_site()}\n"


def _lines(order: Order) -> str:
    lines = [
        f"- {item.title}: {format_money(item.unit_amount_minor, item.currency)}"
        for item in order.items
    ]
    if order.discount_minor:
        label = f"Discount ({order.promotion_code})" if order.promotion_code else "Discount"
        lines.append(f"- {label}: -{format_money(order.discount_minor, order.currency)}")
    return "\n".join(lines)


def render(template: str, context: dict[str, Any]) -> tuple[str, str]:
    """Return (subject, text) for a template."""
    brand = _brand()
    name = context.get("name") or "there"
    order: Order | None = context.get("order")
    if template == "verify_email":
        return (
            f"Confirm your email for {brand}",
            f"Hello {name},\n\nPlease confirm your email address to finish setting up your "
            f"account:\n\n{context['link']}\n\nThis link expires in {context['hours']} hours. "
            + (
                "Confirming adds the purchases made with this email address to the account, "
                "so only confirm if you created it. "
                if context.get("claims_purchases")
                else ""
            )
            + "If you did not create an account, you can ignore this email."
            + _signature(),
        )
    if template == "password_reset":
        return (
            f"Reset your {brand} password",
            f"Hello {name},\n\nSomeone asked to reset the password for your account. To choose "
            f"a new password, open this link:\n\n{context['link']}\n\nIt expires in "
            f"{context['minutes']} minutes and can be used once. If this wasn't you, ignore "
            "this email; your password has not changed." + _signature(),
        )
    if template == "order_confirmation":
        return (
            f"Order {order.number} confirmed",
            f"Hello {name},\n\nThank you for your order. Your payment has been confirmed.\n\n"
            f"Order: {order.number}\n{_lines(order)}\n\nTotal charged: "
            f"{format_money(order.total_minor, order.currency)}"
            + (" (test mode — no real money was charged)" if order.mode == "test" else "")
            + f"\nReceipt: {context.get('receipt_number', '')}\n\n"
            + (
                f"Your downloads: {context['access_link']}"
                if context.get("access_link")
                else f"View your order: {_site()}/account/orders"
            )
            + _signature(),
        )
    if template == "payment_received":
        return (
            f"Receipt {context.get('receipt_number', '')} for order {order.number}",
            f"Hello {name},\n\nThis is your receipt.\n\nReceipt: {context.get('receipt_number')}\n"
            f"Order: {order.number}\nDate: {context.get('paid_at', '')}\n{_lines(order)}\n\n"
            f"Amount paid: {format_money(order.total_minor, order.currency)}\n"
            f"Payment reference: {context.get('reference', '')}\n"
            + ("Mode: TEST (no real money was charged)\n" if order.mode == "test" else "")
            + "\nPrices are in the currency shown; no currency conversion was applied by us."
            + _signature(),
        )
    if template == "payment_failed":
        return (
            f"Payment not completed for order {order.number}",
            f"Hello {name},\n\nYour payment for order {order.number} was not completed, so you "
            "have not been charged by us for this attempt. "
            + (
                "You can try again from the checkout page in the browser you used, or start a "
                f"new checkout from the shop:\n\n{_site()}/shop"
                if order.is_guest
                else f"You can try again from your account:\n\n{_site()}/account/orders"
            )
            + "\n\nIf money left your account, contact us with the order number and we'll "
            "investigate." + _signature(),
        )
    if template == "download_instructions" and context.get("access_link"):
        products = "\n".join(f"- {t}" for t in context.get("products", []))
        return (
            "Your downloads are ready",
            f"Hello {name},\n\nThank you for your purchase. Download your resources here:\n"
            f"{products}\n\n{context['access_link']}\n\nThis private link works for "
            f"{context['hours']} hours; don't share it. You can ask for a new link at any time "
            f"from {_site()}/purchases using this email address.\n\nWant a permanent library? "
            f"Create an account with this email address at {_site()}/register and confirm it: "
            "your purchases will appear there." + _signature(),
        )
    if template == "guest_access":
        return (
            f"Your {brand} purchases",
            f"Hello {name},\n\nHere is a private link to the purchases made with this email "
            f"address:\n\n{context['access_link']}\n\nIt works for {context['hours']} hours and "
            "replaces any earlier link. If you didn't ask for this, you can ignore this email."
            + _signature(),
        )
    if template == "download_instructions":
        products = "\n".join(f"- {t}" for t in context.get("products", []))
        return (
            "Your downloads are ready",
            f"Hello {name},\n\nThese resources are now in your library:\n{products}\n\n"
            f"Sign in and open your library to download them at any time:\n"
            f"{_site()}/account/library\n\nDownload links are created when you click "
            "Download and expire after a few minutes, so please download from your library "
            "rather than sharing links." + _signature(),
        )
    if template == "membership_activated":
        return (
            f"Welcome to {context['plan_name']}",
            f"Hello {name},\n\nYour membership is active. Your payment was verified and the "
            f"included courses and resources are now open in your account:\n\n"
            f"{_site()}/account/membership\n\nCurrent period ends: {context['period_end']}"
            + ("\n\nTest mode: no real money was charged." if context.get("test") else "")
            + _signature(),
        )
    test_note = "\n\nTest mode: no real money was charged." if context.get("test") else ""
    if template == "membership_renewed":
        return (
            f"Your {context['plan_name']} membership has renewed",
            f"Hello {name},\n\nThank you: your renewal payment was verified and your membership "
            f"continues. Current period ends: {context['period_end']}.\n\n"
            f"{_site()}/account/membership" + test_note + _signature(),
        )
    if template == "membership_payment_failed":
        return (
            f"We couldn't take your {context['plan_name']} payment",
            f"Hello {name},\n\nYour membership renewal payment didn't go through. Paystack will "
            "try again; you can also update your card from your membership page:\n\n"
            f"{_site()}/account/membership\n\nIf the payment still hasn't succeeded, your "
            f"membership access ends on {context['access_until']}. Anything you bought "
            "separately stays yours." + test_note + _signature(),
        )
    if template == "membership_cancelled":
        return (
            f"Your {context['plan_name']} membership is cancelled",
            f"Hello {name},\n\nYour membership won't renew and you won't be charged again. You "
            f"keep access until {context['access_until']}. You can resume before then from "
            f"your membership page:\n\n{_site()}/account/membership" + test_note + _signature(),
        )
    if template == "membership_recurring_unavailable":
        return (
            f"Your {context['plan_name']} membership won't renew automatically",
            f"Hello {name},\n\nThank you for joining. Your membership is active until "
            f"{context['access_until']}, but automatic renewal couldn't be set up "
            f"({context.get('reason') or 'Paystack could not confirm it'}). You won't be "
            "charged again. To continue after that date, join again from the membership page "
            f"with a debit or credit card:\n\n{_site()}/membership" + test_note + _signature(),
        )
    if template == "membership_ended":
        why = {
            "payment_failed": "because the renewal payment didn't go through",
            "cancelled": "as you requested",
            "refunded": "because the payment was refunded",
        }.get(context.get("reason", ""), "")
        return (
            f"Your {context['plan_name']} membership has ended",
            f"Hello {name},\n\nYour membership has ended{(' ' + why) if why else ''}. Courses "
            "and resources you bought separately stay in your account. You're welcome back "
            f"any time:\n\n{_site()}/membership" + test_note + _signature(),
        )
    if template == "refund_confirmation":
        return (
            f"Refund processed for order {order.number}",
            f"Hello {name},\n\nA refund of {format_money(context['amount_minor'], order.currency)} "
            f"for order {order.number} has been processed by our payment provider. It can take "
            "several business days to appear, depending on your bank or mobile money "
            "provider."
            + ("\n\nAccess to the refunded downloads has ended." if context.get("revoked") else "")
            + _signature(),
        )
    if template in ("certificate_issued", "certificate_reissued"):
        course = context["course_title"]
        opening = (
            f"we have issued a new certificate of completion for {course}. It replaces your "
            "earlier certificate, which is no longer valid."
            if template == "certificate_reissued"
            else f"congratulations on completing {course}. Your certificate of completion is ready."
        )
        return (
            f"Your certificate of completion: {course}",
            f"Hello {name},\n\n{opening}\n\nDownload your certificate (PDF) from your "
            f"course page after signing in:\n{context['link']}\n\nAnyone can confirm it is "
            f"genuine at this address, which is also printed on the certificate:\n"
            f"{context['verify_url']}\n\nCertificate ID: {context['code']}\n\nThis is a "
            "platform-issued certificate of completion, not an accredited qualification."
            + _signature(),
        )
    raise KeyError(template)


TEMPLATES = (
    "certificate_issued",
    "certificate_reissued",
    "verify_email",
    "password_reset",
    "order_confirmation",
    "payment_received",
    "payment_failed",
    "download_instructions",
    "guest_access",
    "refund_confirmation",
    "membership_activated",
    "membership_renewed",
    "membership_payment_failed",
    "membership_cancelled",
    "membership_ended",
    "membership_recurring_unavailable",
)


def send(
    template: str,
    to: str,
    context: dict[str, Any],
    *,
    customer: Customer | None = None,
    order: Order | None = None,
) -> str:
    """Send a template and record the real outcome. Never raises for delivery problems."""
    subject, text = render(template, context)
    try:
        from .email_html import to_html

        html = to_html(subject, text, _brand())
        method = mail.send(mail.EmailMessage(to=to, subject=subject, text=text, html=html))
        status = STATUS_BY_BACKEND.get(method, "sent")
    except mail.MailNotConfiguredError:
        status = "not_configured"
    except mail.MailDeliveryError:
        status = "failed"
    db.session.add(
        EmailDelivery(
            template=template,
            recipient=to,
            customer_id=customer.id if customer else None,
            order_id=order.id if order else None,
            status=status,
        )
    )
    return status
