"""Small request-validation helpers used by API routes."""

from .errors import Problem


def field(body, key, limit=500):
    value = body.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise Problem(400, 'Invalid ' + key)
    return value.strip()


def query_options(query):
    """Validate common list-query controls and return normalized options."""
    query = query or {}
    try:
        page = int(query.get('page', 1))
        page_size = int(query.get('page_size', query.get('limit', 25)))
    except (TypeError, ValueError) as error:
        raise Problem(400, 'Invalid pagination parameters', code='invalid_pagination') from error
    if page < 1 or page_size < 1 or page_size > 100:
        raise Problem(400, 'Pagination must use page >= 1 and page_size between 1 and 100',
                      code='invalid_pagination')
    paginated = any(key in query for key in ('page', 'page_size', 'limit'))
    return {'page': page, 'page_size': page_size, 'paginated': paginated}


def paginate(items, options):
    """Return a legacy list unless pagination was explicitly requested."""
    if not options['paginated']:
        return items
    start = (options['page'] - 1) * options['page_size']
    end = start + options['page_size']
    return {'items': items[start:end], 'pagination': {
        'page': options['page'], 'page_size': options['page_size'],
        'total': len(items), 'pages': (len(items) + options['page_size'] - 1) // options['page_size']
    }}


