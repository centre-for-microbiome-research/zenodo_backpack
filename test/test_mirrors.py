#!/usr/bin/env python3

# Offline tests for downloading via mirrors listed in the Zenodo record as
# related identifiers ("Is identical to"). Zenodo itself is faked with a local
# HTTP server and monkeypatched metadata retrieval.

import hashlib
import os.path
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path = [os.path.join(os.path.dirname(os.path.realpath(__file__)), '..')] + sys.path

import zenodo_backpack
from zenodo_backpack import ZenodoBackpackCreator, ZenodoBackpackDownloader, mirror_urls_from_metadata

DATA = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'data', 'test_folder1')
ARCHIVE_NAME = 'test_folder1.zb.tar.gz'
DATA_VERSION = '0.1'


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        archive = os.path.join(cls.tmp, ARCHIVE_NAME)
        ZenodoBackpackCreator().create(DATA, archive, DATA_VERSION)
        with open(archive, 'rb') as f:
            cls.content = f.read()
        cls.md5 = hashlib.md5(cls.content).hexdigest()
        content = cls.content
        # Same size as the real archive but different bytes
        corrupt = bytes(b ^ 0xff for b in content[:100]) + content[100:]
        cls.requests_log = requests_log = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _body(self):
                path = self.path.split('?')[0]
                if path in ('/zenodo/' + ARCHIVE_NAME, '/good/' + ARCHIVE_NAME):
                    return content
                if path == '/corrupt/' + ARCHIVE_NAME:
                    return corrupt
                if path == '/short/' + ARCHIVE_NAME:
                    return content[:-10]
                if path == '/html':
                    return b'<html>a landing page</html>'
                return None

            def _respond(self, send_body):
                requests_log.append((self.command, self.path))
                body = self._body()
                if body is None:
                    self.send_response(404)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                start = 0
                range_header = self.headers.get('Range')
                if range_header:
                    start = int(range_header.split('=')[1].split('-')[0])
                    self.send_response(206)
                    self.send_header('Content-Range', 'bytes {}-{}/{}'.format(start, len(body) - 1, len(body)))
                else:
                    self.send_response(200)
                self.send_header('Content-Length', str(len(body) - start))
                self.end_headers()
                if send_body:
                    self.wfile.write(body[start:])

            def do_GET(self):
                if self.path.split('?')[0] == '/truncated/' + ARCHIVE_NAME:
                    # Advertise the full size but close the connection early
                    requests_log.append((self.command, self.path))
                    self.send_response(200)
                    self.send_header('Content-Length', str(len(content)))
                    self.end_headers()
                    self.wfile.write(content[:10])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                self._respond(True)

            def do_HEAD(self):
                self._respond(False)

        cls.server = HTTPServer(('localhost', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = 'http://localhost:{}'.format(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        shutil.rmtree(cls.tmp)

    def setUp(self):
        del self.requests_log[:]

    def url(self, kind):
        return '{}/{}/{}'.format(self.base, kind, ARCHIVE_NAME)

    def zenodo_url(self):
        return self.url('zenodo')

    def metadata(self, related_identifiers=None, files=None):
        if files is None:
            files = [{
                'key': ARCHIVE_NAME,
                'size': len(self.content),
                'checksum': 'md5:' + self.md5,
                'links': {'self': self.zenodo_url()},
            }]
        md = {'version': DATA_VERSION}
        if related_identifiers is not None:
            md['related_identifiers'] = related_identifiers
        return {'metadata': md, 'files': files}

    def mirrors_rel(self, *urls):
        return [{'identifier': u, 'relation': 'isIdenticalTo', 'scheme': 'url'} for u in urls]

    def downloader(self, metadata):
        d = ZenodoBackpackDownloader()
        d._retrieve_record_ID = lambda doi: '12345'
        d._retrieve_record_metadata = lambda record_id, version: (metadata, metadata['files'])
        return d

    def download(self, metadata, **kwargs):
        d = self.downloader(metadata)
        with tempfile.TemporaryDirectory() as out:
            zb = d.download_and_extract(out, '10.5281/zenodo.12345', **kwargs)
            self.assertEqual(zb.data_version_string(), DATA_VERSION)
            self.assertFalse(os.path.exists(os.path.join(out, ARCHIVE_NAME)))

    def gets(self):
        return [p for (c, p) in self.requests_log if c == 'GET']

    # --- parsing related identifiers

    def test_mirror_urls_from_metadata(self):
        md = {'metadata': {'related_identifiers': [
            {'identifier': 'https://a.example/x.tar.gz', 'relation': 'isIdenticalTo', 'scheme': 'url'},
            {'identifier': 'https://github.com/x/y', 'relation': 'isSupplementTo', 'scheme': 'url'},
            {'identifier': '10.1093/foo', 'relation': 'isIdenticalTo', 'scheme': 'doi'},
            {'identifier': 'https://b.example/x.tar.gz', 'relation_type': {'id': 'isidenticalto'}, 'scheme': 'url'},
            {'identifier': 'https://a.example/x.tar.gz', 'relation': 'isidenticalto', 'scheme': 'URL'},
        ]}}
        self.assertEqual(['https://a.example/x.tar.gz', 'https://b.example/x.tar.gz'],
                         mirror_urls_from_metadata(md))
        self.assertEqual([], mirror_urls_from_metadata({'metadata': {}}))

    # --- download_and_extract

    def test_no_mirrors_uses_zenodo(self):
        self.download(self.metadata())
        self.assertEqual(['/zenodo/' + ARCHIVE_NAME], self.gets())

    def test_good_mirror_used_in_preference(self):
        self.download(self.metadata(self.mirrors_rel(self.url('good'))))
        self.assertEqual(['/good/' + ARCHIVE_NAME], self.gets())

    def test_use_mirrors_false(self):
        self.download(self.metadata(self.mirrors_rel(self.url('good'))), use_mirrors=False)
        self.assertEqual(['/zenodo/' + ARCHIVE_NAME], self.gets())

    def test_404_mirror_falls_back(self):
        self.download(self.metadata(self.mirrors_rel(self.url('missing'))))
        # 404 is not retried
        self.assertEqual(['/missing/' + ARCHIVE_NAME, '/zenodo/' + ARCHIVE_NAME], self.gets())

    def test_corrupt_mirror_falls_back(self):
        self.download(self.metadata(self.mirrors_rel(self.url('corrupt'))))
        self.assertEqual(['/corrupt/' + ARCHIVE_NAME, '/zenodo/' + ARCHIVE_NAME], self.gets())

    def test_wrong_size_mirror_falls_back(self):
        self.download(self.metadata(self.mirrors_rel(self.base + '/html', self.url('short'))))
        self.assertEqual(['/html', '/short/' + ARCHIVE_NAME, '/zenodo/' + ARCHIVE_NAME], self.gets())

    def test_dead_mirror_falls_back(self):
        self.download(self.metadata(self.mirrors_rel('http://localhost:1/' + ARCHIVE_NAME)),
                      download_retries=1)
        self.assertEqual(['/zenodo/' + ARCHIVE_NAME], self.gets())

    def test_truncated_mirror_falls_back(self):
        self.download(self.metadata(self.mirrors_rel(self.url('truncated'))), download_retries=2)
        # Connection errors mid-stream are retried, then Zenodo is used
        self.assertEqual(['/truncated/' + ARCHIVE_NAME] * 2 + ['/zenodo/' + ARCHIVE_NAME], self.gets())

    def test_check_truncated_mirror(self):
        d = self.downloader(self.metadata())
        results = d.check_mirrors('10.5281/zenodo.12345', mirrors=[self.url('truncated')])
        self.assertEqual([zenodo_backpack.MIRROR_UNREACHABLE], [r.status for r in results])

    def test_mirrors_tried_in_record_order(self):
        self.download(self.metadata(self.mirrors_rel(self.url('missing'), self.url('good'))))
        self.assertEqual(['/missing/' + ARCHIVE_NAME, '/good/' + ARCHIVE_NAME], self.gets())

    def test_all_sources_bad_raises(self):
        md = self.metadata(self.mirrors_rel(self.url('corrupt')))
        md['files'][0]['links']['self'] = self.url('missing')
        with self.assertRaises(zenodo_backpack.ZenodoConnectionException):
            self.download(md)

    def test_multiple_files_raises(self):
        f = self.metadata()['files'][0]
        with self.assertRaises(zenodo_backpack.ZenodoBackpackMalformedException):
            self.download(self.metadata(files=[f, dict(f, key='other.tar.gz')]))

    def test_partial_download_resumed_from_mirror(self):
        d = self.downloader(self.metadata(self.mirrors_rel(self.url('good'))))
        with tempfile.TemporaryDirectory() as out:
            with open(os.path.join(out, ARCHIVE_NAME), 'wb') as f:
                f.write(self.content[:50])
            d.download_and_extract(out, '10.5281/zenodo.12345')
        self.assertEqual(['/good/' + ARCHIVE_NAME], self.gets())

    # --- check_mirrors

    def test_check_mirrors_from_record(self):
        d = self.downloader(self.metadata(self.mirrors_rel(self.url('good'), self.url('corrupt'))))
        results = d.check_mirrors('10.5281/zenodo.12345')
        self.assertEqual([(self.url('good'), zenodo_backpack.MIRROR_OK),
                          (self.url('corrupt'), zenodo_backpack.MIRROR_MD5_MISMATCH)],
                         [(r.url, r.status) for r in results])

    def test_check_candidate_mirrors(self):
        # Candidate mirrors need not be in the record
        d = self.downloader(self.metadata())
        results = d.check_mirrors('10.5281/zenodo.12345', mirrors=[
            self.url('good'), self.url('short'), self.url('missing'), 'http://localhost:1/x'])
        self.assertEqual([zenodo_backpack.MIRROR_OK, zenodo_backpack.MIRROR_SIZE_MISMATCH,
                          zenodo_backpack.MIRROR_UNREACHABLE, zenodo_backpack.MIRROR_UNREACHABLE],
                         [r.status for r in results])

    def test_check_mirrors_size_only(self):
        d = self.downloader(self.metadata())
        results = d.check_mirrors('10.5281/zenodo.12345', size_only=True, mirrors=[
            self.url('good'), self.url('corrupt'), self.url('short')])
        # corrupt has the right size, so passes a size-only check
        self.assertEqual([zenodo_backpack.MIRROR_OK, zenodo_backpack.MIRROR_OK,
                          zenodo_backpack.MIRROR_SIZE_MISMATCH],
                         [r.status for r in results])
        self.assertEqual([], self.gets())

    def test_check_mirrors_none_listed(self):
        d = self.downloader(self.metadata())
        self.assertEqual([], d.check_mirrors('10.5281/zenodo.12345'))

    # --- S3 mirrors downloaded with the AWS CLI

    def test_s3_location(self):
        s3 = zenodo_backpack.s3_location
        self.assertEqual(('singlem', 'data/x.tar.zst'), s3('https://singlem.s3.amazonaws.com/data/x.tar.zst'))
        self.assertEqual(('my.bucket', 'a/b c'), s3('https://my.bucket.s3.ap-southeast-2.amazonaws.com/a/b%20c'))
        self.assertEqual(('b', 'k'), s3('https://b.s3-us-west-2.amazonaws.com/k'))
        self.assertEqual(('b', 'k/x'), s3('https://s3.amazonaws.com/b/k/x'))
        self.assertEqual(('b', 'k'), s3('https://s3.us-west-2.amazonaws.com/b/k'))
        self.assertEqual(('b', 'archive;v1.tar.gz'), s3('https://b.s3.amazonaws.com/archive;v1.tar.gz'))
        self.assertEqual(('b', '/archive.tar.gz'), s3('https://b.s3.amazonaws.com/%2Farchive.tar.gz'))
        self.assertEqual(('b', '/archive.tar.gz'), s3('https://b.s3.amazonaws.com//archive.tar.gz'))
        self.assertEqual(('b', '/archive.tar.gz'), s3('https://s3.amazonaws.com/b/%2Farchive.tar.gz'))
        for url in ['https://s3.amazonaws.com/b', 'https://b.s3.amazonaws.com/k?X-Amz-Signature=1',
                    'https://b.s3-website-us-east-1.amazonaws.com/k', 'https://zenodo.org/k',
                    'https://b.s3.amazonaws.com/', self.url('good')]:
            self.assertIsNone(s3(url), url)

    def s3_downloader(self, metadata, aws_log):
        '''A downloader treating URLs on the local server as S3 objects in
        bucket "bucket", downloaded with a fake AWS CLI. The fake serves
        good/<archive> correctly, fails to copy cpfail/<archive>, reports the
        wrong size for short/<archive> and does not have any other object.'''
        d = self.downloader(metadata)
        base = self.base + '/'
        d._s3_location = lambda url: ('bucket', url[len(base):]) if url.startswith(base) else None
        fake_dir = tempfile.mkdtemp(dir=self.tmp)
        archive = os.path.join(fake_dir, 'archive')
        with open(archive, 'wb') as f:
            f.write(self.content)
        aws = os.path.join(fake_dir, 'aws')
        with open(aws, 'w') as f:
            f.write('''#!{python}
import json, os, shutil, sys
args = sys.argv[1:]
assert '--no-sign-request' in args
assert 'AWS_PROFILE' not in os.environ
with open({log!r}, 'a') as f:
    f.write(' '.join(args[:2]) + '\\n')
size = {size}
if args[:2] == ['s3api', 'head-object']:
    key = args[args.index('--key') + 1].split('/')[0]
    if key not in ('good', 'cpfail', 'short'):
        sys.stderr.write('An error occurred (404) when calling the HeadObject operation: Not Found\\n')
        sys.exit(254)
    print(json.dumps({{'ContentLength': size - 10 if key == 'short' else size}}))
elif args[:2] == ['s3', 'cp']:
    src, dest = [a for a in args[2:] if not a.startswith('--')]
    if src.startswith('s3://bucket/cpfail/'):
        with open(dest, 'wb') as f:
            f.write(b'partial')
        sys.stderr.write('download failed: connection reset\\n')
        sys.exit(1)
    shutil.copy({archive!r}, dest)
'''.format(python=sys.executable, log=aws_log, size=len(self.content), archive=archive))
        os.chmod(aws, 0o755)
        d.aws_command = aws
        return d

    def aws_calls(self, aws_log):
        if not os.path.exists(aws_log):
            return []
        with open(aws_log) as f:
            return f.read().splitlines()

    def test_s3_mirror_downloaded_with_aws(self):
        aws_log = os.path.join(tempfile.mkdtemp(dir=self.tmp), 'log')
        old_profile = os.environ.get('AWS_PROFILE')
        os.environ['AWS_PROFILE'] = 'nonexistent'
        try:
            d = self.s3_downloader(self.metadata(self.mirrors_rel(self.url('good'))), aws_log)
            with tempfile.TemporaryDirectory() as out:
                zb = d.download_and_extract(out, '10.5281/zenodo.12345')
                self.assertEqual(DATA_VERSION, zb.data_version_string())
        finally:
            if old_profile is None:
                del os.environ['AWS_PROFILE']
            else:
                os.environ['AWS_PROFILE'] = old_profile
        self.assertEqual(['s3api head-object', 's3 cp'], self.aws_calls(aws_log))
        self.assertEqual([], self.gets())

    def test_s3_mirror_inaccessible_to_aws_falls_back_to_http(self):
        # The object can't be accessed by the AWS CLI, so it is downloaded
        # from the same URL over HTTP instead
        aws_log = os.path.join(tempfile.mkdtemp(dir=self.tmp), 'log')
        d = self.s3_downloader(self.metadata(), aws_log)
        self.download_with(d)
        self.assertEqual(['s3api head-object'], self.aws_calls(aws_log))
        self.assertEqual(['/zenodo/' + ARCHIVE_NAME], self.gets())

    def test_s3_mirror_without_aws_cli_uses_http(self):
        d = self.downloader(self.metadata(self.mirrors_rel(self.url('good'))))
        base = self.base + '/'
        d._s3_location = lambda url: ('bucket', url[len(base):]) if url.startswith(base) else None
        d.aws_command = 'definitely-not-an-aws-cli'
        self.download_with(d)
        self.assertEqual(['/good/' + ARCHIVE_NAME], self.gets())

    def test_s3_mirror_wrong_size_falls_back_to_next_source(self):
        aws_log = os.path.join(tempfile.mkdtemp(dir=self.tmp), 'log')
        d = self.s3_downloader(self.metadata(self.mirrors_rel(self.url('short'))), aws_log)
        self.download_with(d)
        self.assertEqual(['s3api head-object', 's3api head-object'], self.aws_calls(aws_log))
        # zenodo source is not "in" the fake bucket, so it falls back to HTTP
        self.assertEqual(['/zenodo/' + ARCHIVE_NAME], self.gets())

    def test_s3_download_failing_part_way_croaks(self):
        aws_log = os.path.join(tempfile.mkdtemp(dir=self.tmp), 'log')
        d = self.s3_downloader(self.metadata(self.mirrors_rel(self.url('cpfail'))), aws_log)
        with tempfile.TemporaryDirectory() as out:
            with self.assertRaises(zenodo_backpack.S3DownloadException):
                d.download_and_extract(out, '10.5281/zenodo.12345')
        # no retry, and no fallback to other sources
        self.assertEqual(['s3api head-object', 's3 cp'], self.aws_calls(aws_log))
        self.assertEqual([], self.gets())

    def download_with(self, d):
        with tempfile.TemporaryDirectory() as out:
            zb = d.download_and_extract(out, '10.5281/zenodo.12345')
            self.assertEqual(DATA_VERSION, zb.data_version_string())

    # --- update_mirrors

    def updater(self, metadata, fail_on=None):
        '''An updater whose Zenodo deposit API calls are recorded and faked.
        The deposition has an unrelated related identifier as well as the
        mirrors in metadata.'''
        metadata = dict(metadata, id=12345)
        updater = zenodo_backpack.ZenodoMirrorUpdater('token', downloader=self.downloader(metadata))
        deposit = {'metadata': {
            'title': 'x', 'version': DATA_VERSION,
            'related_identifiers': [{'identifier': 'https://github.com/x/y', 'relation': 'isSupplementTo'}] +
            list(metadata['metadata'].get('related_identifiers', []))}}
        updater.calls = calls = []

        def api(method, path, json=None):
            calls.append((method, path))
            if fail_on == (method, path):
                raise zenodo_backpack.ZenodoEditException('fake failure')
            if method == 'GET':
                return deposit
            if method == 'PUT':
                deposit['metadata'] = json['metadata']
                return deposit
            if path.endswith('/publish'):
                return deposit
            return None
        updater._api = api
        updater.deposit = deposit
        return updater

    def test_update_mirrors_add(self):
        u = self.updater(self.metadata(self.mirrors_rel(self.url('good'))))
        other = self.url('good') + '?other'
        mirrors = u.update_mirrors('10.5281/zenodo.12345', add=[other, self.url('good')])
        self.assertEqual([self.url('good'), other], mirrors)
        dep = 'deposit/depositions/12345'
        self.assertEqual([('POST', dep + '/actions/edit'), ('GET', dep), ('PUT', dep),
                          ('POST', dep + '/actions/publish')], u.calls)
        related = u.deposit['metadata']['related_identifiers']
        self.assertEqual('https://github.com/x/y', related[0]['identifier'])
        self.assertEqual({'identifier': other, 'relation': 'isIdenticalTo', 'scheme': 'url'}, related[-1])
        # the added mirror was checked by downloading it
        self.assertEqual(['/good/' + ARCHIVE_NAME + '?other'], self.gets())

    def test_update_mirrors_remove(self):
        u = self.updater(self.metadata(self.mirrors_rel(self.url('good'), self.url('missing'))))
        mirrors = u.update_mirrors('10.5281/zenodo.12345', remove=[self.url('missing')])
        self.assertEqual([self.url('good')], mirrors)
        self.assertEqual(['https://github.com/x/y', self.url('good')],
                         [r['identifier'] for r in u.deposit['metadata']['related_identifiers']])
        self.assertEqual([], self.gets())

    def test_update_mirrors_no_change(self):
        u = self.updater(self.metadata(self.mirrors_rel(self.url('good'))))
        self.assertEqual([self.url('good')], u.update_mirrors(
            '10.5281/zenodo.12345', add=[self.url('good')], remove=[self.url('missing')]))
        self.assertEqual([], u.calls)

    def test_update_mirrors_failed_check(self):
        u = self.updater(self.metadata())
        with self.assertRaises(zenodo_backpack.MirrorCheckFailedException):
            u.update_mirrors('10.5281/zenodo.12345', add=[self.url('corrupt')])
        self.assertEqual([], u.calls)
        # unless checks are turned off
        u.update_mirrors('10.5281/zenodo.12345', add=[self.url('corrupt')], check=False)
        self.assertEqual(4, len(u.calls))

    def test_update_mirrors_dry_run(self):
        u = self.updater(self.metadata())
        self.assertEqual([self.url('good')], u.update_mirrors(
            '10.5281/zenodo.12345', add=[self.url('good')], dry_run=True))
        self.assertEqual([], u.calls)

    def test_update_mirrors_failure_discards_edit(self):
        dep = 'deposit/depositions/12345'
        u = self.updater(self.metadata(), fail_on=('POST', dep + '/actions/publish'))
        with self.assertRaises(zenodo_backpack.ZenodoEditException):
            u.update_mirrors('10.5281/zenodo.12345', add=[self.url('good')], check=False)
        self.assertEqual(('POST', dep + '/actions/discard'), u.calls[-1])

    def test_api_url_used_for_record_lookups(self):
        urls = []

        class Response:
            text = '{"hits": {"hits": [{"id": 7, "metadata": {"version": "0.1"}, "files": []}]}}'

        def fake_get(url, **kwargs):
            urls.append(url)
            return Response()
        real_get = zenodo_backpack.requests.get
        zenodo_backpack.requests.get = fake_get
        try:
            u = zenodo_backpack.ZenodoMirrorUpdater('token', api_url='https://sandbox.zenodo.org/api/')
            d = u.downloader
            # sandbox DOIs are not registered, so are not resolved through doi.org
            self.assertEqual('123', d._retrieve_record_ID('10.5072/zenodo.123'))
            d._retrieve_record_json('123')
            d._retrieve_record_metadata('123', '0.1')
        finally:
            zenodo_backpack.requests.get = real_get
        self.assertEqual(['https://sandbox.zenodo.org/api/records/123',
                          'https://sandbox.zenodo.org/api/records/123/versions'], urls)
        self.assertEqual('https://sandbox.zenodo.org/api', u.api_url)

    def test_update_mirrors_requires_token(self):
        with self.assertRaises(zenodo_backpack.ZenodoEditException):
            zenodo_backpack.ZenodoMirrorUpdater(None)


if __name__ == '__main__':
    unittest.main()
