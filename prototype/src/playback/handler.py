import json
import os
import uuid
import boto3
from datetime import datetime, timezone, timedelta

dynamodb = boto3.resource('dynamodb')

MEMBERSHIPS_TABLE = os.environ['MEMBERSHIPS_TABLE']
SESSIONS_TABLE    = os.environ['SESSIONS_TABLE']
CDN_DOMAIN        = os.environ['CDN_DOMAIN']

memberships = dynamodb.Table(MEMBERSHIPS_TABLE)
sessions    = dynamodb.Table(SESSIONS_TABLE)

CORS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Headers': 'content-type',
    'Access-Control-Allow-Methods': 'POST, OPTIONS',
}


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': CORS, 'body': json.dumps(body)}


def lambda_handler(event, context):
    print(json.dumps({'routeKey': event.get('routeKey'), 'pathParameters': event.get('pathParameters')}))

    route = event.get('routeKey', '')

    if route == 'POST /playback':
        return handle_start(event)
    if route == 'POST /playback/{sessionId}/end':
        session_id = (event.get('pathParameters') or {}).get('sessionId')
        return handle_end(event, session_id)

    return respond(404, {'error': 'Not found'})


def handle_start(event):
    try:
        body = json.loads(event.get('body') or '{}')
    except json.JSONDecodeError:
        return respond(400, {'error': 'Invalid JSON'})

    user_id  = body.get('userId')
    video_id = body.get('videoId')
    if not user_id or not video_id:
        return respond(400, {'error': 'userId and videoId are required'})

    # Check membership
    result = memberships.get_item(Key={'userId': user_id})
    item = result.get('Item')
    if not item:
        return respond(404, {'error': 'Membership not found'})
    if item.get('status') != 'ACTIVE':
        return respond(403, {'error': 'Inactive membership'})

    max_screens = int(item.get('maxScreens', 1))

    # Count active sessions for this user
    resp = sessions.query(
        IndexName='userId-index',
        KeyConditionExpression='userId = :uid',
        FilterExpression='#s = :active',
        ExpressionAttributeNames={'#s': 'status'},
        ExpressionAttributeValues={':uid': user_id, ':active': 'ACTIVE'},
    )
    active_count = resp.get('Count', 0)

    if active_count >= max_screens:
        return respond(409, {'error': f'Screen limit reached ({active_count}/{max_screens})'})

    # Create session
    session_id = str(uuid.uuid4())
    now        = datetime.now(timezone.utc)
    expires_at = int((now + timedelta(hours=24)).timestamp())

    sessions.put_item(Item={
        'sessionId': session_id,
        'userId':    user_id,
        'videoId':   video_id,
        'status':    'ACTIVE',
        'startedAt': now.isoformat(),
        'expiresAt': expires_at,
    })

    print(f'Session created: {session_id} user={user_id} video={video_id}')
    return respond(200, {
        'sessionId':   session_id,
        'manifestUrl': f'https://{CDN_DOMAIN}/videos/{video_id}/master.m3u8',
    })


def handle_end(event, session_id):
    if not session_id:
        return respond(400, {'error': 'sessionId is required'})

    try:
        body = json.loads(event.get('body') or '{}')
    except json.JSONDecodeError:
        return respond(400, {'error': 'Invalid JSON'})

    pct = body.get('percentWatched', 0)
    try:
        pct = int(pct)
        if not 0 <= pct <= 100:
            raise ValueError
    except (TypeError, ValueError):
        return respond(400, {'error': 'percentWatched must be an integer 0–100'})

    try:
        sessions.update_item(
            Key={'sessionId': session_id},
            UpdateExpression='SET #s = :ended, percentWatched = :pct, endedAt = :ts',
            ConditionExpression='attribute_exists(sessionId)',
            ExpressionAttributeNames={'#s': 'status'},
            ExpressionAttributeValues={
                ':ended': 'ENDED',
                ':pct':   pct,
                ':ts':    datetime.now(timezone.utc).isoformat(),
            },
        )
    except dynamodb.meta.client.exceptions.ConditionalCheckFailedException:
        return respond(404, {'error': 'Session not found'})

    print(f'Session ended: {session_id} pct={pct}')
    return respond(200, {'sessionId': session_id, 'status': 'ENDED'})
