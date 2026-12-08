from django.http import JsonResponse


def salud(request):
    return JsonResponse({"ok": True})
