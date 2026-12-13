from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def enviar_aviso(plantilla, destinatarios, contexto):
    """Envía un aviso en texto y HTML.

    Usa correos/<plantilla>_asunto.txt, correos/<plantilla>.txt y correos/<plantilla>.html.
    """
    asunto = render_to_string(f"correos/{plantilla}_asunto.txt", contexto).strip()
    mensaje = EmailMultiAlternatives(
        subject=f"{settings.EMAIL_SUBJECT_PREFIX}{asunto}",
        body=render_to_string(f"correos/{plantilla}.txt", contexto),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=list(destinatarios),
    )
    mensaje.attach_alternative(
        render_to_string(f"correos/{plantilla}.html", contexto), "text/html"
    )
    mensaje.send()
