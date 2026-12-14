from auth import login


def login_view(request):
    return login(request.user, request.password)
