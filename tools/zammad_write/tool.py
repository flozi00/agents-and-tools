"""
title: Zammad Write API
description: Write tool for Zammad — create and update tickets, add articles, tags and time accounting entries, and maintain users and organizations.
author: flozi00
version: 0.1.0
requirements: requests
"""

import json
import os
import re
from typing import Any, Dict, List, Optional

import requests
from pydantic import BaseModel, Field

MAX_TEXT = 64 * 1024
MAX_SHORT = 512
MAX_TAG = 128
MAX_LIST = 100
MAX_EXTRA_FIELDS = 64
RESPONSE_LIMIT = 8 * 1024 * 1024
ERROR_LIMIT = 500

# The advertised functions are the complete reachable surface. Every path this
# tool may request is listed here; anything else is refused before a socket is
# opened, so a caller cannot reach an endpoint the catalog does not describe.
ALLOWED_PATHS = (
    re.compile(r'^/api/v1/users/me$'),
    re.compile(r'^/api/v1/tickets$'),
    re.compile(r'^/api/v1/tickets/\d+$'),
    re.compile(r'^/api/v1/tickets/\d+/time_accountings$'),
    re.compile(r'^/api/v1/ticket_articles$'),
    re.compile(r'^/api/v1/tags/add$'),
    re.compile(r'^/api/v1/tags/remove$'),
    re.compile(r'^/api/v1/users$'),
    re.compile(r'^/api/v1/users/\d+$'),
    re.compile(r'^/api/v1/organizations$'),
    re.compile(r'^/api/v1/organizations/\d+$'),
)

ALLOWED_METHODS = {'GET', 'POST', 'PUT', 'DELETE'}

# Zammad removes a tag with DELETE and a JSON body; every other write is a POST
# or PUT. Anything else is refused.
DELETE_PATHS = {'/api/v1/tags/remove'}

FIELD_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,63}$')
TAG_RE = re.compile(r'^[^,\r\n\t]{1,128}$')
MINUTES_RE = re.compile(r'^\d{1,6}(?:\.\d{1,4})?$')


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


def short(value: Any, limit: int = MAX_SHORT) -> str:
    text = re.sub(r'\s+', ' ', str(value if value is not None else '')).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + '…'


def text_field(value: Any, label: str, limit: int = MAX_TEXT) -> str:
    text = str(value if value is not None else '').strip()
    if len(text) > limit:
        raise Exception(f'{label} exceeds {limit} characters.')
    return text


def identifier(value: Any, label: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise Exception(f'{label} must be a positive integer id.')
    if number < 1:
        raise Exception(f'{label} must be a positive integer id.')
    return number


def optional_identifier(value: Any, label: str) -> Optional[int]:
    if value in (None, '', 0, '0'):
        return None
    return identifier(value, label)


def minutes(value: Any) -> str:
    text = str(value if value is not None else '').strip()
    if not MINUTES_RE.match(text):
        raise Exception("time_unit must be a decimal number of minutes, e.g. '15' or '60.0'.")
    if float(text) <= 0:
        raise Exception('time_unit must be greater than zero.')
    return text


def tag_value(value: Any) -> str:
    text = str(value if value is not None else '').strip()
    if not TAG_RE.match(text):
        raise Exception(f'tag must be 1 to {MAX_TAG} characters without commas or line breaks.')
    return text


def email_value(value: Any, label: str) -> str:
    text = str(value if value is not None else '').strip()
    if '@' not in text or len(text) > 254:
        raise Exception(f'{label} must be an email address.')
    return text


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
        mail_recipient_domains: str = Field(
            default_factory=lambda: get_env_value('ZAMMAD_MAIL_RECIPIENT_DOMAINS'),
            description=(
                'Optional comma-separated recipient domains that may receive '
                'ticket email. Empty allows any domain the token may reach.'
            ),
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

    def _assert_path(self, method: str, path: str) -> None:
        if method not in ALLOWED_METHODS:
            raise Exception(f'Refused to send {method}: not a supported method.')
        if not any(pattern.match(path) for pattern in ALLOWED_PATHS):
            raise Exception(f'Refused to request {path}: not part of the write surface.')
        if method == 'DELETE' and path not in DELETE_PATHS:
            raise Exception(f'Refused to send DELETE {path}.')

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

    def _send(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Any:
        self._assert_path(method, path)
        url = self._base_url() + path
        headers = {
            'Authorization': f'Token token={self._token()}',
            'Accept': 'application/json',
            'User-Agent': self._user_agent(),
        }
        if json_body is not None:
            headers['Content-Type'] = 'application/json'
        try:
            response = self._session.request(
                method,
                url,
                params=params,
                json=json_body,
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
                f'Zammad {method} {path} failed ({response.status_code}): {self._error_text(body)}'
            )
        if not body:
            return {}
        try:
            return json.loads(body.decode('utf-8', 'replace'))
        except ValueError:
            return {'raw': body.decode('utf-8', 'replace')[:ERROR_LIMIT]}

    def _mail_domains(self) -> List[str]:
        raw = (self.valves.mail_recipient_domains or '').replace(';', ',')
        domains: List[str] = []
        for part in raw.split(','):
            domain = part.strip().lower().lstrip('@')
            if domain:
                domains.append(domain)
        return domains

    def _assert_recipient_allowed(self, address: str) -> None:
        domains = self._mail_domains()
        if not domains:
            return
        email = (address or '').strip().lower()
        if '@' not in email:
            raise Exception('Refused to send email: the ticket has no resolvable customer address.')
        domain = email.rsplit('@', 1)[1]
        if domain not in domains:
            raise Exception(
                f'Refused to send email to {domain}: not in the allowed recipient domains.'
            )

    def _customer_email(self, customer: Any) -> str:
        value = str(customer if customer is not None else '').strip()
        if not value:
            raise Exception('customer must not be empty.')
        if '@' in value:
            return value
        user = self._send('GET', f'/api/v1/users/{identifier(value, "customer")}')
        email = str((user or {}).get('email') or '').strip() if isinstance(user, dict) else ''
        if '@' not in email:
            raise Exception('Refused to send email: the customer has no email address.')
        return email

    def _ticket_customer_email(self, ticket_id: int) -> str:
        payload = self._send('GET', f'/api/v1/tickets/{ticket_id}', params={'expand': 'true'})
        ticket = payload if isinstance(payload, dict) else {}
        customer = ticket.get('customer')
        if isinstance(customer, dict):
            email = str(customer.get('email') or '').strip()
            if '@' in email:
                return email
            customer = customer.get('id')
        if customer in (None, ''):
            raise Exception('Refused to send email: the ticket has no resolvable customer.')
        user = self._send('GET', f'/api/v1/users/{identifier(customer, "customer_id")}')
        email = str((user or {}).get('email') or '').strip() if isinstance(user, dict) else ''
        if '@' not in email:
            raise Exception('Refused to send email: the ticket has no resolvable customer.')
        return email

    def _merge_extra(self, payload: Dict[str, Any], extra_fields: Any) -> None:
        if not extra_fields:
            return
        if not isinstance(extra_fields, dict):
            raise Exception('extra_fields must be an object of Zammad field names to values.')
        if len(extra_fields) > MAX_EXTRA_FIELDS:
            raise Exception(f'extra_fields accepts at most {MAX_EXTRA_FIELDS} entries.')
        for key, value in extra_fields.items():
            name = str(key).strip()
            if not FIELD_RE.match(name):
                raise Exception(f'extra_fields key {name!r} is not a valid Zammad field name.')
            if name in payload:
                raise Exception(f'extra_fields must not override {name!r}.')
            payload[name] = value

    def _member_emails(self, members: Any) -> List[str]:
        if not members:
            return []
        if not isinstance(members, list):
            raise Exception('members must be a list of user email addresses.')
        if len(members) > MAX_LIST:
            raise Exception(f'members accepts at most {MAX_LIST} entries.')
        return [email_value(member, 'members entry') for member in members]

    def _article(
        self,
        body: Any,
        subject: Any,
        article_type: Any,
        internal: Any,
        sender: Any,
        content_type: Any,
    ) -> Dict[str, Any]:
        article: Dict[str, Any] = {
            'body': text_field(body, 'article body'),
            'type': (str(article_type or 'note').strip() or 'note'),
            'internal': bool(internal),
            'sender': (str(sender or 'Agent').strip() or 'Agent'),
            'content_type': (str(content_type or 'text/plain').strip() or 'text/plain'),
        }
        if not article['body']:
            raise Exception('article body must not be empty.')
        subject_text = str(subject if subject is not None else '').strip()
        if subject_text:
            article['subject'] = text_field(subject_text, 'article subject', MAX_SHORT)
        return article

    def _ticket_summary(self, payload: Any) -> str:
        ticket = payload if isinstance(payload, dict) else {}
        if not ticket:
            return 'Zammad returned no ticket object.'
        return '\n'.join(
            (
                f"Ticket #{ticket.get('id')} saved.",
                f"  number: {short(ticket.get('number'), 64)}",
                f"  title: {short(ticket.get('title'), 200)}",
                f"  state_id: {short(ticket.get('state_id'), 32)}",
                f"  priority_id: {short(ticket.get('priority_id'), 32)}",
                f"  group_id: {short(ticket.get('group_id'), 32)}",
                f"  owner_id: {short(ticket.get('owner_id'), 32)}",
                f"  customer_id: {short(ticket.get('customer_id'), 32)}",
            )
        )

    def test_connection(self) -> str:
        """
        Check the Zammad connection and access token. Returns the signed-in user
        with id, login, name and role ids.
        """
        payload = self._send('GET', '/api/v1/users/me')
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

    def create_ticket(
        self,
        title: str,
        group: str,
        customer: str,
        article_body: str,
        article_subject: str = '',
        article_type: str = 'note',
        article_internal: bool = False,
        article_sender: str = 'Agent',
        content_type: str = 'text/plain',
        priority: str = '',
        state: str = '',
        owner_id: int = 0,
        organization_id: int = 0,
        pending_time: str = '',
        note: str = '',
        extra_fields: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Create a ticket with an initial article. The default article type 'note'
        is an internal note and sends no email; type 'email' sends mail to the
        ticket customer and is checked against the allowed recipient domains.
        customer is an email address or a user id.
        """
        payload: Dict[str, Any] = {
            'title': text_field(title, 'title', MAX_SHORT),
            'group': text_field(group, 'group', MAX_SHORT),
            'article': self._article(
                article_body,
                article_subject,
                article_type,
                article_internal,
                article_sender,
                content_type,
            ),
        }
        if not payload['title']:
            raise Exception('title must not be empty.')
        if not payload['group']:
            raise Exception('group must not be empty.')
        customer_value = str(customer if customer is not None else '').strip()
        if not customer_value:
            raise Exception('customer must not be empty.')
        if '@' in customer_value:
            payload['customer'] = text_field(customer_value, 'customer', MAX_SHORT)
        else:
            payload['customer_id'] = identifier(customer_value, 'customer')
        if str(payload['article']['type']).strip().lower() == 'email':
            self._assert_recipient_allowed(self._customer_email(customer_value))
        for key, value in (
            ('priority', priority),
            ('state', state),
            ('pending_time', pending_time),
            ('note', note),
        ):
            text = str(value if value is not None else '').strip()
            if text:
                payload[key] = text_field(text, key)
        owner = optional_identifier(owner_id, 'owner_id')
        if owner is not None:
            payload['owner_id'] = owner
        organization = optional_identifier(organization_id, 'organization_id')
        if organization is not None:
            payload['organization_id'] = organization
        self._merge_extra(payload, extra_fields)
        return self._ticket_summary(self._send('POST', '/api/v1/tickets', json_body=payload))

    def update_ticket(
        self,
        ticket_id: int,
        title: str = '',
        group: str = '',
        priority: str = '',
        state: str = '',
        owner_id: int = 0,
        pending_time: str = '',
        note: str = '',
        article_body: str = '',
        article_subject: str = '',
        article_type: str = 'note',
        article_internal: bool = False,
        article_sender: str = 'Agent',
        content_type: str = 'text/plain',
        extra_fields: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Update a ticket and optionally add a new article in the same call. At
        least one field or an article body is required. The default article type
        'note' sends no email; type 'email' is checked against the allowed
        recipient domains.
        """
        number = identifier(ticket_id, 'ticket_id')
        payload: Dict[str, Any] = {}
        for key, value in (
            ('title', title),
            ('group', group),
            ('priority', priority),
            ('state', state),
            ('pending_time', pending_time),
            ('note', note),
        ):
            text = str(value if value is not None else '').strip()
            if text:
                payload[key] = text_field(text, key)
        owner = optional_identifier(owner_id, 'owner_id')
        if owner is not None:
            payload['owner_id'] = owner
        body = str(article_body if article_body is not None else '').strip()
        if body:
            article = self._article(
                body,
                article_subject,
                article_type,
                article_internal,
                article_sender,
                content_type,
            )
            if str(article['type']).strip().lower() == 'email':
                self._assert_recipient_allowed(self._ticket_customer_email(number))
            payload['article'] = article
        if not payload:
            raise Exception('update_ticket needs at least one field or an article body.')
        self._merge_extra(payload, extra_fields)
        return self._ticket_summary(
            self._send('PUT', f'/api/v1/tickets/{number}', json_body=payload)
        )

    def add_article(
        self,
        ticket_id: int,
        body: str,
        subject: str = '',
        type: str = 'note',
        internal: bool = False,
        sender: str = 'Agent',
        content_type: str = 'text/plain',
        time_unit: str = '',
    ) -> str:
        """
        Add an article to an existing ticket. The default type 'note' is an
        internal note and sends no email; type 'email' sends mail to the ticket
        customer and is checked against the allowed recipient domains.
        """
        number = identifier(ticket_id, 'ticket_id')
        article = self._article(body, subject, type, internal, sender, content_type)
        article['ticket_id'] = number
        if str(article['type']).strip().lower() == 'email':
            self._assert_recipient_allowed(self._ticket_customer_email(number))
        booked = str(time_unit if time_unit is not None else '').strip()
        if booked:
            article['time_unit'] = minutes(booked)
        payload = self._send('POST', '/api/v1/ticket_articles', json_body=article)
        saved = payload if isinstance(payload, dict) else {}
        return '\n'.join(
            (
                f"Article #{saved.get('id')} added to ticket {number}.",
                f"  type: {short(saved.get('type'), 32)}",
                f"  sender: {short(saved.get('sender'), 32)}",
                f"  internal: {'yes' if saved.get('internal') else 'no'}",
                f"  created: {short(saved.get('created_at'), 32)}",
            )
        )

    def add_ticket_tag(self, ticket_id: int, tag: str) -> str:
        """
        Add one tag to a ticket. Zammad creates the tag if it does not exist and
        the token's user may do so.
        """
        number = identifier(ticket_id, 'ticket_id')
        value = tag_value(tag)
        self._send(
            'POST',
            '/api/v1/tags/add',
            json_body={'item': value, 'object': 'Ticket', 'o_id': number},
        )
        return f'Tag {value!r} added to ticket {number}.'

    def remove_ticket_tag(self, ticket_id: int, tag: str) -> str:
        """Remove one tag from a ticket."""
        number = identifier(ticket_id, 'ticket_id')
        value = tag_value(tag)
        self._send(
            'DELETE',
            '/api/v1/tags/remove',
            json_body={'item': value, 'object': 'Ticket', 'o_id': str(number)},
        )
        return f'Tag {value!r} removed from ticket {number}.'

    def add_time_accounting(self, ticket_id: int, time_unit: str, type_id: int) -> str:
        """
        Book a time accounting entry on a ticket. time_unit is a decimal string
        in minutes, e.g. '15' or '60.0'; type_id is a Zammad time accounting type
        id.
        """
        number = identifier(ticket_id, 'ticket_id')
        payload = self._send(
            'POST',
            f'/api/v1/tickets/{number}/time_accountings',
            json_body={'time_unit': minutes(time_unit), 'type_id': identifier(type_id, 'type_id')},
        )
        saved = payload if isinstance(payload, dict) else {}
        return '\n'.join(
            (
                f"Time accounting #{saved.get('id')} booked on ticket {number}.",
                f"  time_unit: {short(saved.get('time_unit'), 32)}",
                f"  type_id: {short(saved.get('type_id'), 32)}",
                f"  created: {short(saved.get('created_at'), 32)}",
            )
        )

    def create_user(
        self,
        firstname: str,
        lastname: str,
        email: str,
        login: str = '',
        organization: str = '',
        active: bool = True,
        vip: bool = False,
        note: str = '',
        extra_fields: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Create a Zammad user. firstname, lastname and email are required. Agents
        cannot set roles or passwords; Zammad applies the default sign-up role.
        """
        payload: Dict[str, Any] = {
            'firstname': text_field(firstname, 'firstname', MAX_SHORT),
            'lastname': text_field(lastname, 'lastname', MAX_SHORT),
            'email': email_value(email, 'email'),
            'active': bool(active),
            'vip': bool(vip),
        }
        if not payload['firstname']:
            raise Exception('firstname must not be empty.')
        if not payload['lastname']:
            raise Exception('lastname must not be empty.')
        for key, value in (('login', login), ('organization', organization), ('note', note)):
            text = str(value if value is not None else '').strip()
            if text:
                payload[key] = text_field(text, key)
        self._merge_extra(payload, extra_fields)
        saved = self._send('POST', '/api/v1/users', json_body=payload)
        user = saved if isinstance(saved, dict) else {}
        return '\n'.join(
            (
                f"User #{user.get('id')} created.",
                f"  login: {short(user.get('login'), 120)}",
                f"  email: {short(user.get('email'), 120)}",
                f"  active: {'yes' if user.get('active') else 'no'}",
            )
        )

    def update_user(
        self,
        user_id: int,
        firstname: str = '',
        lastname: str = '',
        email: str = '',
        login: str = '',
        organization: str = '',
        active: Optional[bool] = None,
        vip: Optional[bool] = None,
        note: str = '',
        extra_fields: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Update a Zammad user. At least one field is required. Agents cannot set
        roles or passwords.
        """
        number = identifier(user_id, 'user_id')
        payload: Dict[str, Any] = {}
        for key, value in (
            ('firstname', firstname),
            ('lastname', lastname),
            ('login', login),
            ('organization', organization),
            ('note', note),
        ):
            text = str(value if value is not None else '').strip()
            if text:
                payload[key] = text_field(text, key)
        address = str(email if email is not None else '').strip()
        if address:
            payload['email'] = email_value(address, 'email')
        if active is not None:
            payload['active'] = bool(active)
        if vip is not None:
            payload['vip'] = bool(vip)
        if not payload:
            raise Exception('update_user needs at least one field.')
        self._merge_extra(payload, extra_fields)
        saved = self._send('PUT', f'/api/v1/users/{number}', json_body=payload)
        user = saved if isinstance(saved, dict) else {}
        return '\n'.join(
            (
                f"User #{user.get('id') or number} updated.",
                f"  login: {short(user.get('login'), 120)}",
                f"  email: {short(user.get('email'), 120)}",
                f"  active: {'yes' if user.get('active') else 'no'}",
            )
        )

    def create_organization(
        self,
        name: str,
        shared: bool = False,
        domain: str = '',
        domain_assignment: bool = False,
        active: bool = True,
        vip: bool = False,
        note: str = '',
        members: Optional[List[str]] = None,
        extra_fields: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Create a Zammad organization. name is required; members is a list of user
        email addresses.
        """
        payload: Dict[str, Any] = {
            'name': text_field(name, 'name', MAX_SHORT),
            'shared': bool(shared),
            'domain_assignment': bool(domain_assignment),
            'active': bool(active),
            'vip': bool(vip),
        }
        if not payload['name']:
            raise Exception('name must not be empty.')
        for key, value in (('domain', domain), ('note', note)):
            text = str(value if value is not None else '').strip()
            if text:
                payload[key] = text_field(text, key)
        addresses = self._member_emails(members)
        if addresses:
            payload['members'] = addresses
        self._merge_extra(payload, extra_fields)
        saved = self._send('POST', '/api/v1/organizations', json_body=payload)
        organization = saved if isinstance(saved, dict) else {}
        return '\n'.join(
            (
                f"Organization #{organization.get('id')} created.",
                f"  name: {short(organization.get('name'), 200)}",
                f"  domain: {short(organization.get('domain'), 120)}",
                f"  active: {'yes' if organization.get('active') else 'no'}",
            )
        )

    def update_organization(
        self,
        organization_id: int,
        name: str = '',
        shared: Optional[bool] = None,
        domain: str = '',
        domain_assignment: Optional[bool] = None,
        active: Optional[bool] = None,
        vip: Optional[bool] = None,
        note: str = '',
        members: Optional[List[str]] = None,
        extra_fields: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Update a Zammad organization. At least one field is required; members is a
        list of user email addresses.
        """
        number = identifier(organization_id, 'organization_id')
        payload: Dict[str, Any] = {}
        for key, value in (('name', name), ('domain', domain), ('note', note)):
            text = str(value if value is not None else '').strip()
            if text:
                payload[key] = text_field(text, key)
        for key, value in (
            ('shared', shared),
            ('domain_assignment', domain_assignment),
            ('active', active),
            ('vip', vip),
        ):
            if value is not None:
                payload[key] = bool(value)
        addresses = self._member_emails(members)
        if addresses:
            payload['members'] = addresses
        if not payload:
            raise Exception('update_organization needs at least one field.')
        self._merge_extra(payload, extra_fields)
        saved = self._send('PUT', f'/api/v1/organizations/{number}', json_body=payload)
        organization = saved if isinstance(saved, dict) else {}
        return '\n'.join(
            (
                f"Organization #{organization.get('id') or number} updated.",
                f"  name: {short(organization.get('name'), 200)}",
                f"  domain: {short(organization.get('domain'), 120)}",
                f"  active: {'yes' if organization.get('active') else 'no'}",
            )
        )
