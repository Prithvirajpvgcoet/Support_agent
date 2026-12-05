class Problem(Exception):
    """An expected API error with an HTTP status code."""

    def __init__(self, status, message, code=None):
        self.status = status
        self.code = code or {
            400: 'invalid_request', 401: 'unauthorized', 403: 'forbidden',
            404: 'not_found', 409: 'conflict', 415: 'unsupported_media_type'
        }.get(status, 'request_failed')
        super().__init__(message)

