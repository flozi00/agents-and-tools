"""
title: Zammad Read-Only API
description: Read-only EU-Prompt tool for Zammad — search and read tickets, articles, tags, time accounting, users, groups, states, priorities and organizations.
author: flozi00
version: 0.1.0
requirements: requests
"""

import html
import json
import os
import re
from typing import Any, Dict, List, Optional

import requests
from pydantic import BaseModel, Field

# Response bodies are truncated before they reach the model. Zammad article
# bodies are HTML and can be long; the compact views below stay readable.
MAX_BODY = 8000
MAX_SHORT = 512
MAX_PAGE_SIZE = 100
RESPONSE_LIMIT = 8 * 1024 * 1024
ERROR_LIMIT = 500

# The advertised functions are the complete reachable surface. Every path this
# tool may request is listed here; anything else is refused before a socket is
# opened, so a caller cannot reach an endpoint the catalog does not describe.
ALLOWED_PATHS = (
    re.compile(r'^/api/v1/users/me$'),
    re.compile(r'^/api/v1/tickets$'),
    re.compile(r'^/api/v1/tickets/search$'),
    re.compile(r'^/api/v1/tickets/\d+$'),
    re.compile(r'^/api/v1/tickets/\d+/time_accountings$'),
    re.compile(r'^/api/v1/ticket_articles/by_ticket/\d+$'),
    re.compile(r'^/api/v1/ticket_articles/\d+$'),
    re.compile(r'^/api/v1/tags$'),
    re.compile(r'^/api/v1/users/search$'),
    re.compile(r'^/api/v1/users/\d+$'),
    re.compile(r'^/api/v1/groups$'),
    re.compile(r'^/api/v1/ticket_states$'),
    re.compile(r'^/api/v1/ticket_priorities$'),
    re.compile(r'^/api/v1/organizations$'),
    re.compile(r'^/api/v1/organizations/\d+$'),
)


def get_env_value(*keys: str) -> str:
    for key in keys:
        value = os.getenv(key)
        if value:
            return value.strip()
    return ''


def tls_verification() -> bool:
    """TLS verification stays on unless the deployment explicitly disables it."""
    raw = (os.getenv('AIOHTTP_CLIENT_SESSION_SSL', '') or '').strip().lower()
    return raw not in {'false', '0', 'no', 'off'}


def collapse(value: str) -> str:
    """Turn an HTML fragment into one line of plain text."""
    text = re.sub(r'(?is)<(script|style)\b.*?</\1>', ' ', value or '')
    text = re.sub(r'(?i)<br\s*/?>', '\n', text)
    text = re.sub(r'(?i)</(p|div|li|tr|h[1-6])>', '\n', text)
    text = re.sub(r'(?s)<[^>]+>', ' ', text)
    text = html.unescape(text)
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in text.splitlines()]
    return '\n'.join(line for line in lines if line)


def plain_text(value: str) -> str:
    text = value or ''
    if re.search(r'(?i)<(p|div|br|span|table|ul|ol|li|h[1-6])\b', text):
        return collapse(text)
    return text.strip()


def tidy(value: str, limit: int = MAX_BODY) -> str:
    text = (value or '').strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + ' …[truncated]'


def short(value: Any, limit: int = MAX_SHORT) -> str:
    text = re.sub(r'\s+', ' ', str(value if value is not None else '')).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + '…'


def name_of(value: Any) -> str:
    if isinstance(value, dict):
        for key in ('name', 'title', 'value', 'id'):
            if value.get(key) not in (None, ''):
                return short(value[key])
        return ''
    return short(value)


def person_of(value: Any) -> str:
    if isinstance(value, dict):
        joined = ' '.join(
            part for part in (value.get('firstname'), value.get('lastname')) if part
        ).strip()
        if joined:
            return short(joined)
        for key in ('email', 'login', 'name', 'id'):
            if value.get(key) not in (None, ''):
                return short(value[key])
        return ''
    return short(value)


def resolve(payload: Any, kind: str, value: Any) -> str:
    """Resolve an id against the expanded object or the response's asset hash."""
    if isinstance(value, dict):
        return person_of(value) if kind == 'User' else name_of(value)
    assets = payload.get('assets') if isinstance(payload, dict) else None
    if isinstance(assets, dict) and value not in (None, ''):
        bucket = assets.get(kind)
        if isinstance(bucket, dict):
            entry = bucket.get(str(value))
            if isinstance(entry, dict):
                return person_of(entry) if kind == 'User' else name_of(entry)
    return short(value)


def items_of(payload: Any, key: str) -> List[Any]:
    if isinstance(payload, dict):
        found = payload.get(key)
        return found if isinstance(found, list) else []
    return payload if isinstance(payload, list) else []


def page_size(value: Any, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    if number < 1:
        return default
    return min(number, MAX_PAGE_SIZE)


def page_number(value: Any) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 1
    return max(number, 1)


def identifier(value: Any, label: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise Exception(f'{label} must be a positive integer id.')
    if number < 1:
        raise Exception(f'{label} must be a positive integer id.')
    return number


class Tools:
    class Valves(BaseModel):
        base_url: str = Field(
            default_factory=lambda: get_env_value(
                'ZAMMAD_URL',
                'ZAMMAD_BASE_URL',
                'ZAMMAD_API_URL',
            ),
            description='Zammad base URL, e.g. https://your-zammad.example.com',
        )
        api_token: str = Field(
            default_factory=lambda: get_env_value(
                'ZAMMAD_API_TOKEN',
                'ZAMMAD_TOKEN',
            ),
            description='Zammad API token of a user with agent or admin rights',
        )
        request_timeout_seconds: int = Field(
            default=int(os.getenv('ZAMMAD_REQUEST_TIMEOUT_SECONDS', '30') or '30'),
            description='HTTP timeout in seconds',
        )

    def __init__(self):
        self.valves = self.Valves()
        self._session = requests.Session()

    def _user_agent(self) -> str:
        return 'EU-Prompt-Zammad-Tool/0.1.0'

    def _base_url(self) -> str:
        base_url = (self.valves.base_url or '').strip().rstrip('/')
        if not base_url:
            raise Exception('Zammad is not configured. Set the base URL valve or ZAMMAD_URL.')
        if base_url.endswith('/api/v1'):
            base_url = base_url[: -len('/api/v1')]
        if not re.match(r'^https?://', base_url, re.IGNORECASE):
            raise Exception('Zammad base URL must start with http:// or https://.')
        return base_url

    def _token(self) -> str:
        token = (self.valves.api_token or '').strip()
        if not token:
            raise Exception('Zammad is not configured. Set the API token valve or ZAMMAD_API_TOKEN.')
        return token

    def _assert_path(self, path: str) -> None:
        if not any(pattern.match(path) for pattern in ALLOWED_PATHS):
            raise Exception(f'Refused to request {path}: not part of the read-only surface.')

    def _read_bounded(self, response: requests.Response) -> bytes:
        chunks: List[bytes] = []
        total = 0
        for chunk in response.iter_content(64 * 1024):
            if not chunk:
                continue
            total += len(chunk)
            if total > RESPONSE_LIMIT:
                raise Exception('Zammad response exceeded the 8 MiB limit.')
            chunks.append(chunk)
        return b''.join(chunks)

    def _error_text(self, body: bytes) -> str:
        text = body.decode('utf-8', 'replace').strip()
        try:
            payload = json.loads(text)
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            for key in ('error', 'error_messages', 'message', 'detail'):
                if payload.get(key):
                    text = str(payload[key])
                    break
        text = re.sub(r'\s+', ' ', text).strip()
        return text[:ERROR_LIMIT] if text else 'no response body'

    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        self._assert_path(path)
        url = self._base_url() + path
        headers = {
            'Authorization': f'Token token={self._token()}',
            'Accept': 'application/json',
            'User-Agent': self._user_agent(),
        }
        try:
            response = self._session.get(
                url,
                params=params,
                headers=headers,
                timeout=self.valves.request_timeout_seconds,
                allow_redirects=False,
                stream=True,
                verify=tls_verification(),
            )
        except requests.RequestException as exc:
            raise Exception(f'Zammad request failed: {type(exc).__name__}') from exc
        try:
            body = self._read_bounded(response)
        finally:
            response.close()
        if response.status_code >= 400:
            raise Exception(
                f'Zammad GET {path} failed ({response.status_code}): {self._error_text(body)}'
            )
        if not body:
            return {}
        try:
            return json.loads(body.decode('utf-8', 'replace'))
        except ValueError as exc:
            raise Exception(f'Zammad GET {path} returned no JSON.') from exc

    def _ticket_row(self, payload: Any, ticket: Dict[str, Any]) -> str:
        return ' | '.join(
            (
                f"#{ticket.get('id')}",
                short(ticket.get('title'), 120) or '(no title)',
                resolve(payload, 'TicketState', ticket.get('state')),
                resolve(payload, 'TicketPriority', ticket.get('priority')),
                resolve(payload, 'Group', ticket.get('group')),
                resolve(payload, 'User', ticket.get('owner')),
                resolve(payload, 'User', ticket.get('customer')),
                short(ticket.get('updated_at'), 32),
            )
        )

    def _ticket_view(self, payload: Any, ticket: Dict[str, Any]) -> str:
        lines = [
            f"Ticket #{ticket.get('id')}: {short(ticket.get('title'), 200) or '(no title)'}",
            f"  number: {short(ticket.get('number'), 64)}",
            f"  state: {resolve(payload, 'TicketState', ticket.get('state'))}",
            f"  priority: {resolve(payload, 'TicketPriority', ticket.get('priority'))}",
            f"  group: {resolve(payload, 'Group', ticket.get('group'))}",
            f"  owner: {resolve(payload, 'User', ticket.get('owner')) or '(unassigned)'}",
            f"  customer: {resolve(payload, 'User', ticket.get('customer'))}",
            f"  organization: {resolve(payload, 'Organization', ticket.get('organization'))}",
            f"  created: {short(ticket.get('created_at'), 32)}",
            f"  updated: {short(ticket.get('updated_at'), 32)}",
        ]
        if ticket.get('pending_time'):
            lines.append(f"  pending: {short(ticket.get('pending_time'), 32)}")
        if ticket.get('note'):
            lines.append(f"  note: {tidy(str(ticket.get('note')), MAX_SHORT)}")
        return '\n'.join(lines)

    def _article_view(self, article: Dict[str, Any], with_body: bool = True) -> str:
        header = ' | '.join(
            (
                f"#{article.get('id')}",
                short(article.get('created_at'), 32),
                short(article.get('type'), 32),
                short(article.get('sender'), 32),
                'internal' if article.get('internal') else 'external',
                short(article.get('from'), 120),
            )
        )
        if not with_body:
            return header
        body = plain_text(str(article.get('body') or ''))
        return header + '\n' + tidy(body)

    def _user_row(self, payload: Any, user: Dict[str, Any]) -> str:
        joined = ' '.join(
            part for part in (user.get('firstname'), user.get('lastname')) if part
        ).strip()
        return ' | '.join(
            (
                f"#{user.get('id')}",
                short(joined) or '(no name)',
                short(user.get('email'), 120),
                short(user.get('login'), 120),
                resolve(payload, 'Organization', user.get('organization')),
                'active' if user.get('active') else 'inactive',
            )
        )

    def _organization_row(self, organization: Dict[str, Any]) -> str:
        return ' | '.join(
            (
                f"#{organization.get('id')}",
                short(organization.get('name'), 120) or '(no name)',
                short(organization.get('domain'), 120),
                'active' if organization.get('active') else 'inactive',
                'vip' if organization.get('vip') else '',
            )
        ).rstrip(' |')

    def test_connection(self) -> str:
        """
        Check the Zammad connection and access token. Returns the signed-in user
        with id, login, name and role ids.
        """
        payload = self._get('/api/v1/users/me')
        user = payload if isinstance(payload, dict) else {}
        joined = ' '.join(
            part for part in (user.get('firstname'), user.get('lastname')) if part
        ).strip()
        role_ids = user.get('role_ids')
        role_ids = role_ids if isinstance(role_ids, list) else []
        return '\n'.join(
            (
                'Zammad connection OK.',
                f"  id: {user.get('id')}",
                f"  login: {short(user.get('login'), 120)}",
                f"  name: {short(joined) or '(no name)'}",
                f"  email: {short(user.get('email'), 120)}",
                f"  role_ids: {role_ids}",
            )
        )

    def search_tickets(
        self,
        query: str,
        limit: int = 25,
        page: int = 1,
        sort_by: str = '',
        order_by: str = '',
    ) -> str:
        """
        Search tickets with Zammad's search syntax, e.g. 'printer' or
        'state:open AND priority:3 high'. Returns compact ticket rows; use
        get_ticket for one ticket and list_ticket_articles for its messages.
        """
        text = (query or '').strip()
        if not text:
            raise Exception('query must not be empty.')
        params: Dict[str, Any] = {
            'query': text,
            'limit': page_size(limit, 25),
            'page': page_number(page),
            'expand': 'true',
        }
        if (sort_by or '').strip():
            params['sort_by'] = (sort_by or '').strip()
        if (order_by or '').strip():
            params['order_by'] = (order_by or '').strip()
        payload = self._get('/api/v1/tickets/search', params)
        tickets = items_of(payload, 'tickets')
        if not tickets:
            return f'No tickets matched {short(text, 120)!r}.'
        lines = [f'{len(tickets)} ticket(s) for {short(text, 120)!r}:']
        lines.extend('  ' + self._ticket_row(payload, ticket) for ticket in tickets)
        return '\n'.join(lines)

    def list_tickets(
        self,
        page: int = 1,
        per_page: int = 25,
        sort_by: str = '',
        order_by: str = '',
        full: bool = False,
    ) -> str:
        """
        List tickets page by page. Returns compact ticket rows; pass full=true
        for Zammad's raw objects.
        """
        params: Dict[str, Any] = {
            'page': page_number(page),
            'per_page': page_size(per_page, 25),
            'expand': 'true',
        }
        if (sort_by or '').strip():
            params['sort_by'] = (sort_by or '').strip()
        if (order_by or '').strip():
            params['order_by'] = (order_by or '').strip()
        payload = self._get('/api/v1/tickets', params)
        if full:
            return tidy(json.dumps(payload, ensure_ascii=False, indent=2))
        tickets = items_of(payload, 'tickets')
        page_value = params['page']
        if not tickets:
            return f'No tickets on page {page_value}.'
        lines = [f'{len(tickets)} ticket(s) on page {page_value}:']
        lines.extend('  ' + self._ticket_row(payload, ticket) for ticket in tickets)
        return '\n'.join(lines)

    def get_ticket(self, ticket_id: int, full: bool = False) -> str:
        """
        Get one ticket with names for group, state, priority, owner, customer
        and organization. Pass full=true for Zammad's raw object.
        """
        number = identifier(ticket_id, 'ticket_id')
        payload = self._get(f'/api/v1/tickets/{number}', {'expand': 'true'})
        if full:
            return tidy(json.dumps(payload, ensure_ascii=False, indent=2))
        ticket = payload if isinstance(payload, dict) else {}
        if not ticket:
            raise Exception(f'Ticket {number} was not returned by Zammad.')
        return self._ticket_view(payload, ticket)

    def list_ticket_articles(self, ticket_id: int, full: bool = False) -> str:
        """
        List a ticket's articles (messages, notes, emails) oldest first. HTML
        bodies are returned as plain text; pass full=true for Zammad's raw
        objects including HTML.
        """
        number = identifier(ticket_id, 'ticket_id')
        payload = self._get(f'/api/v1/ticket_articles/by_ticket/{number}')
        if full:
            return tidy(json.dumps(payload, ensure_ascii=False, indent=2))
        articles = items_of(payload, 'articles')
        if not articles:
            return f'Ticket {number} has no articles.'
        lines = [f'{len(articles)} article(s) on ticket {number}:']
        lines.extend(self._article_view(article) for article in articles)
        return '\n\n'.join(lines)

    def get_article(self, article_id: int) -> str:
        """Get one ticket article by id, with its body as plain text."""
        number = identifier(article_id, 'article_id')
        payload = self._get(f'/api/v1/ticket_articles/{number}')
        article = payload if isinstance(payload, dict) else {}
        if not article:
            raise Exception(f'Article {number} was not returned by Zammad.')
        return self._article_view(article)

    def list_ticket_tags(self, ticket_id: int) -> str:
        """List the tags of one ticket."""
        number = identifier(ticket_id, 'ticket_id')
        payload = self._get('/api/v1/tags', {'object': 'Ticket', 'o_id': number})
        tags = items_of(payload, 'tags')
        if not tags:
            return f'Ticket {number} has no tags.'
        return f'Ticket {number} tags: ' + ', '.join(short(tag, 64) for tag in tags)

    def list_ticket_time_accountings(self, ticket_id: int) -> str:
        """List the time accounting entries of one ticket."""
        number = identifier(ticket_id, 'ticket_id')
        payload = self._get(f'/api/v1/tickets/{number}/time_accountings')
        entries = items_of(payload, 'time_accountings')
        if not entries:
            return f'Ticket {number} has no time accounting entries.'
        lines = [f'{len(entries)} time accounting entry(ies) on ticket {number}:']
        for entry in entries:
            lines.append(
                '  '
                + ' | '.join(
                    (
                        f"#{entry.get('id')}",
                        f"time_unit: {short(entry.get('time_unit'), 32)}",
                        f"type_id: {short(entry.get('type_id'), 32)}",
                        f"created: {short(entry.get('created_at'), 32)}",
                    )
                )
            )
        return '\n'.join(lines)

    def search_users(self, query: str, limit: int = 25, page: int = 1) -> str:
        """Search users by name, email or login. Returns compact user rows."""
        text = (query or '').strip()
        if not text:
            raise Exception('query must not be empty.')
        payload = self._get(
            '/api/v1/users/search',
            {
                'query': text,
                'limit': page_size(limit, 25),
                'page': page_number(page),
                'expand': 'true',
            },
        )
        users = items_of(payload, 'users')
        if not users:
            return f'No users matched {short(text, 120)!r}.'
        lines = [f'{len(users)} user(s) for {short(text, 120)!r}:']
        lines.extend('  ' + self._user_row(payload, user) for user in users)
        return '\n'.join(lines)

    def get_user(self, user_id: int) -> str:
        """
        Get one user with login, name, email, organization, roles and active
        state.
        """
        number = identifier(user_id, 'user_id')
        payload = self._get(f'/api/v1/users/{number}', {'expand': 'true'})
        user = payload if isinstance(payload, dict) else {}
        if not user:
            raise Exception(f'User {number} was not returned by Zammad.')
        joined = ' '.join(
            part for part in (user.get('firstname'), user.get('lastname')) if part
        ).strip()
        role_ids = user.get('role_ids')
        role_ids = role_ids if isinstance(role_ids, list) else []
        return '\n'.join(
            (
                f"User #{user.get('id')}: {short(joined) or '(no name)'}",
                f"  login: {short(user.get('login'), 120)}",
                f"  email: {short(user.get('email'), 120)}",
                f"  organization: {resolve(payload, 'Organization', user.get('organization'))}",
                f"  role_ids: {role_ids}",
                f"  active: {'yes' if user.get('active') else 'no'}",
                f"  vip: {'yes' if user.get('vip') else 'no'}",
                f"  created: {short(user.get('created_at'), 32)}",
            )
        )

    def list_groups(self) -> str:
        """List the groups (queues) of the Zammad instance with id, name and active state."""
        payload = self._get('/api/v1/groups')
        groups = items_of(payload, 'groups')
        if not groups:
            return 'No groups are visible to this token.'
        lines = [f'{len(groups)} group(s):']
        for group in groups:
            lines.append(
                '  '
                + ' | '.join(
                    (
                        f"#{group.get('id')}",
                        short(group.get('name'), 120) or '(no name)',
                        'active' if group.get('active') else 'inactive',
                    )
                )
            )
        return '\n'.join(lines)

    def list_ticket_states(self) -> str:
        """List the ticket states with id, name, state type and defaults."""
        payload = self._get('/api/v1/ticket_states')
        states = items_of(payload, 'states')
        if not states:
            return 'No ticket states are visible to this token.'
        lines = [f'{len(states)} ticket state(s):']
        for state in states:
            flags = [
                label
                for key, label in (
                    ('default_create', 'default_create'),
                    ('default_follow_up', 'default_follow_up'),
                    ('active', 'active'),
                )
                if state.get(key)
            ]
            lines.append(
                '  '
                + ' | '.join(
                    (
                        f"#{state.get('id')}",
                        short(state.get('name'), 120) or '(no name)',
                        short(state.get('state_type_id'), 32),
                        ','.join(flags),
                    )
                ).rstrip(' |')
            )
        return '\n'.join(lines)

    def list_ticket_priorities(self) -> str:
        """List the ticket priorities with id, name and active state."""
        payload = self._get('/api/v1/ticket_priorities')
        priorities = items_of(payload, 'priorities')
        if not priorities:
            return 'No ticket priorities are visible to this token.'
        lines = [f'{len(priorities)} ticket priority(ies):']
        for priority in priorities:
            lines.append(
                '  '
                + ' | '.join(
                    (
                        f"#{priority.get('id')}",
                        short(priority.get('name'), 120) or '(no name)',
                        'active' if priority.get('active') else 'inactive',
                    )
                )
            )
        return '\n'.join(lines)

    def list_organizations(self, page: int = 1, per_page: int = 25) -> str:
        """List organizations page by page with id, name, domain, active and VIP state."""
        params = {
            'page': page_number(page),
            'per_page': page_size(per_page, 25),
        }
        payload = self._get('/api/v1/organizations', params)
        organizations = items_of(payload, 'organizations')
        page_value = params['page']
        if not organizations:
            return f'No organizations on page {page_value}.'
        lines = [f'{len(organizations)} organization(s) on page {page_value}:']
        lines.extend('  ' + self._organization_row(org) for org in organizations)
        return '\n'.join(lines)

    def get_organization(self, organization_id: int) -> str:
        """Get one organization with name, domain, note, active and VIP state."""
        number = identifier(organization_id, 'organization_id')
        payload = self._get(f'/api/v1/organizations/{number}')
        organization = payload if isinstance(payload, dict) else {}
        if not organization:
            raise Exception(f'Organization {number} was not returned by Zammad.')
        lines = [
            f"Organization #{organization.get('id')}: "
            f"{short(organization.get('name'), 200) or '(no name)'}",
            f"  domain: {short(organization.get('domain'), 120)}",
            f"  shared: {'yes' if organization.get('shared') else 'no'}",
            f"  active: {'yes' if organization.get('active') else 'no'}",
            f"  vip: {'yes' if organization.get('vip') else 'no'}",
            f"  created: {short(organization.get('created_at'), 32)}",
            f"  updated: {short(organization.get('updated_at'), 32)}",
        ]
        if organization.get('note'):
            lines.append(f"  note: {tidy(str(organization.get('note')), MAX_SHORT)}")
        return '\n'.join(lines)
