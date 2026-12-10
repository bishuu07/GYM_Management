from .models import Branch


class BranchMiddleware:
    """Attach request.branch: the branch the user is working in (None = all branches)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.branch = None
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            branch_id = request.session.get("branch_id")
            if user.branch_id and not user.has_role():  # non-owners are locked to their branch
                branch_id = user.branch_id
            if branch_id:
                request.branch = Branch.objects.filter(pk=branch_id, is_active=True).first()
        return self.get_response(request)


def for_branch(qs, request, field="branch"):
    """Filter a queryset by the active branch, if one is selected."""
    if getattr(request, "branch", None):
        return qs.filter(**{field: request.branch})
    return qs


def default_branch(request):
    return getattr(request, "branch", None) or Branch.objects.filter(is_active=True).first()
