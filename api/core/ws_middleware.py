from django.contrib.auth.models import AnonymousUser
from channels.db import database_sync_to_async
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError


@database_sync_to_async
def _authenticate_token(raw_token: str):
    """Return (User, True) if valid, or (AnonymousUser, False) on failure."""
    try:
        auth = JWTAuthentication()
        validated = auth.get_validated_token(raw_token)
        user = auth.get_user(validated)
        return user, True
    except (InvalidToken, TokenError, Exception):
        return AnonymousUser(), False


class JWTAuthMiddleware:
    """
    Channels ASGI middleware that authenticates WebSocket connections via JWT.

    Token resolution order (first valid token wins):
      1. Authorization header:  Authorization: Bearer <token>
      2. Query string:          ?token=<token>

    Sets scope["user"] so consumers can read it directly.
    """

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":
            scope["user"] = await self._resolve_user(scope)
        await self.inner(scope, receive, send)

    async def _resolve_user(self, scope):
        for token in self._iter_tokens(scope):
            user, ok = await _authenticate_token(token)
            if ok:
                return user
        return AnonymousUser()

    @staticmethod
    def _iter_tokens(scope):
        """Yield candidate token strings from header then query string."""
        # 1. Authorization: Bearer <token>
        headers = dict(scope.get("headers", []))
        auth_header = headers.get(b"authorization", b"").decode()
        if auth_header.lower().startswith("bearer "):
            yield auth_header.split(" ", 1)[1].strip()

        # 2. ?token=<token>
        qs = scope.get("query_string", b"").decode()
        for part in qs.split("&"):
            if part.startswith("token="):
                yield part[len("token="):]

