"""Google sign-in: check the ID token that Google's button gave the browser.

The browser sends the token; the server checks it was signed by Google for **this** application
(the audience is the Client ID), has not expired, and that Google says the address is verified.
The checking itself lives in ``app.core.security`` (the one home of the token libraries).
"""

import asyncio

from app.core.exceptions import GoogleSignInError
from app.core.security import GoogleKeys


class GoogleVerifier:
    def __init__(self, client_id: str) -> None:
        self._client_id = client_id
        self._keys = GoogleKeys()

    async def verified_address(self, token: str) -> str:
        """The address Google vouches for.

        Raises:
            GoogleSignInError: The token is not genuine for this application, or unverified.
        """
        claims = await asyncio.to_thread(self._keys.claims, token, self._client_id)
        address = claims.get("email") if claims else None
        if not isinstance(address, str):
            raise GoogleSignInError
        return address
