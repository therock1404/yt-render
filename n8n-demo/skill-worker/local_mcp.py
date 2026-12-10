"""Local n8n MCP client using its configured environment token; never logs credentials."""
import json
import os
import urllib.request


class Client:
    def __init__(self):
        token = os.environ.get('N8N_MCP_TOKEN')
        if not token:
            raise RuntimeError('N8N_MCP_TOKEN is not configured')
        self.headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json',
                        'Accept': 'application/json, text/event-stream'}
        self.sequence = 0
        self.rpc('initialize', {'protocolVersion': '2024-11-05', 'capabilities': {},
                                'clientInfo': {'name': 'local-workflow-operator', 'version': '1.0'}})

    def rpc(self, method, params):
        self.sequence += 1
        request = urllib.request.Request('http://localhost:5678/mcp-server/http',
            data=json.dumps({'jsonrpc': '2.0', 'id': self.sequence, 'method': method, 'params': params}).encode(),
            headers=self.headers)
        with urllib.request.urlopen(request, timeout=60) as response:
            session = response.headers.get('Mcp-Session-Id')
            if session:
                self.headers['Mcp-Session-Id'] = session
            raw = response.read().decode('utf-8')
        if raw.startswith(('event:', 'data:')):
            values = [json.loads(line[5:].strip()) for line in raw.splitlines() if line.startswith('data:')]
            result = next(value for value in values if value.get('id') == self.sequence)
        else:
            result = json.loads(raw)
        if result.get('error'):
            raise RuntimeError(str(result['error']))
        return result['result']

    def call(self, name, arguments):
        result = self.rpc('tools/call', {'name': name, 'arguments': arguments})
        if result.get('structuredContent') is not None:
            return result['structuredContent']
        content = '\n'.join(item.get('text', '') for item in result.get('content', []) if item.get('type') == 'text')
        try:
            return json.loads(content)
        except ValueError:
            return {'message': content, 'isError': result.get('isError', False)}
