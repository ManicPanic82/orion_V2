def check_password(stored, given):
    return stored == given


def login(user, password):
    return check_password(user.password, password)
