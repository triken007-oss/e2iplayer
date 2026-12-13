# -*- coding: utf-8 -*-
LAST_MODIFIED = "13.12.2026"
# Jellyfin - media server of the user in the home network (https://jellyfin.org).
#   The server address, user name and password go into the host settings (e.g. http://192.168.1.10:8096);
#   a user without a password (common in a LAN) leaves the password empty.
#   Login: POST /Users/AuthenticateByName ("Authorization: MediaBrowser ..." header - Jellyfin 10.9+
#   answers 400 to the old X-Emby-Authorization), the token and the user id are kept for the session
#   and asked again when a request answers 401.
#   Browsing: /Users/<id>/Views -> libraries; inside a library the plain item tree (Folder / BoxSet /
#   Series -> Season -> Episode) with paging (StartIndex / Limit); movies, episodes, videos and music
#   videos are VIDEO rows, songs are AUDIO rows.
#   Playback: /Videos/<id>/stream?static=true (direct play of the original file, no transcoding)
#   and /Audio/<id>/stream?static=true for music; the extensionless endpoint answers with the real
#   Content-Type, so it works for mp4 / mkv / ts alike. Covers and streams authorize with the
#   Authorization header whenever the selected player supports it; mini / standard get the token in the
#   playback URL because Enigma2 cannot receive the header from them.
#   Search: searchTerm over the whole server (movies / episodes / videos / audio), 200 rows per page.
# 13.12.2026 - new host
# 13.12.2026 - address copied from the browser (/web/#/...) and without port accepted, X-Emby-Authorization
#              fallback for older servers, login errors say what is wrong (no answer / not Jellyfin / password)
# 13.12.2026 - API key in the settings as an alternative to the password
# 13.12.2026 - playlists, search paging, the default port behind another service, trusted redirects only,
#              covers / external-player streams without a token in the URL, explicit opt-in for unencrypted HTTP
###################################################
# LOCAL import
###################################################
from Plugins.Extensions.IPTVPlayer.components.iptvplayerinit import TranslateTXT as _, SetIPTVPlayerLastHostError
from Plugins.Extensions.IPTVPlayer.components.ihost import CHostBase, CBaseHostClass
from Plugins.Extensions.IPTVPlayer.components.configsecret import ConfigLogin, ConfigSecret
from Plugins.Extensions.IPTVPlayer.tools.iptvtools import printDBG, printExc
from Plugins.Extensions.IPTVPlayer.tools.iptvnaming import formatSxxExx
from Plugins.Extensions.IPTVPlayer.libs.e2ijson import loads as json_loads, dumps as json_dumps
from Plugins.Extensions.IPTVPlayer.p2p3.UrlLib import urllib_quote
from Plugins.Extensions.IPTVPlayer.p2p3.manipulateStrings import ensure_str
from Plugins.Extensions.IPTVPlayer.tools.iptvtypes import strwithmeta
###################################################
# FOREIGN import
###################################################
import re
from urllib.parse import urlsplit, urlunsplit
from Components.config import config, ConfigText, ConfigYesNo, getConfigListEntry
###################################################

config.plugins.iptvplayer.jellyfin_server = ConfigText(default='', fixed_size=False)
config.plugins.iptvplayer.jellyfin_login = ConfigLogin(default='', fixed_size=False)
config.plugins.iptvplayer.jellyfin_password = ConfigSecret(default='', fixed_size=False)
config.plugins.iptvplayer.jellyfin_apikey = ConfigSecret(default='', fixed_size=False)
config.plugins.iptvplayer.jellyfin_allow_http = ConfigYesNo(default=False)


def GetConfigList():
    return [getConfigListEntry(_("Server (e.g. http://192.168.1.10:8096):"), config.plugins.iptvplayer.jellyfin_server),
            getConfigListEntry(_("User name:"), config.plugins.iptvplayer.jellyfin_login),
            getConfigListEntry(_("Password:"), config.plugins.iptvplayer.jellyfin_password),
            getConfigListEntry(_("API key (instead of the password, optional):"), config.plugins.iptvplayer.jellyfin_apikey),
            getConfigListEntry(_("Allow unencrypted HTTP (only in a trusted LAN):"), config.plugins.iptvplayer.jellyfin_allow_http)]


def gettytul():
    return 'Jellyfin'


class Jellyfin(CBaseHostClass):

    PAGE_SIZE = 200
    VIDEO_TYPES = ('Movie', 'Episode', 'Video', 'MusicVideo')
    AUDIO_TYPES = ('Audio',)
    FOLDER_TYPES = ('Folder', 'BoxSet', 'Series', 'Season', 'CollectionFolder', 'MusicAlbum', 'MusicArtist', 'Playlist')

    def __init__(self):
        CBaseHostClass.__init__(self, {'history': 'jellyfin', 'cookie': 'jellyfin.cookie'})
        self.HEADER = self.cm.getDefaultHeader(browser='chrome')
        self.defaultParams = {'header': self.HEADER, 'with_metadata': True}
        self.token = ''
        self.userId = ''
        self.loginFor = None
        self.loginError = ''
        self.baseFix = None
        self.lastUrl = ''
        self.DEFAULT_ICON_URL = ''

    ###################################################
    # helpers
    ###################################################
    def _configServer(self):
        server = ensure_str(config.plugins.iptvplayer.jellyfin_server.value).strip()
        # an address copied from the browser: http://ip:8096/web/#/home.html -> http://ip:8096
        server = server.split('#', 1)[0].split('?', 1)[0].replace('\\', '/').strip()
        if server and '://' not in server:
            server = 'http://' + server
        server = re.sub(r'(?i)/web(/.*)?$', '', server.rstrip('/')).rstrip('/')
        return server

    def _server(self):
        server = self._configServer()
        if self.baseFix and server == self.baseFix[0]:
            return self.baseFix[1]
        return server

    @staticmethod
    def _hasExplicitPort(server):
        try:
            return urlsplit(server).port is not None
        except Exception:
            return True

    @staticmethod
    def _withDefaultPort(server, port=8096):
        try:
            parts = urlsplit(server)
            netloc = parts.netloc
            if not netloc or Jellyfin._hasExplicitPort(server):
                return server
            userinfo = ''
            hostpart = netloc
            if '@' in hostpart:
                userinfo, hostpart = hostpart.rsplit('@', 1)
                userinfo += '@'
            if hostpart.startswith('['):
                if hostpart.endswith(']'):
                    hostpart += ':%d' % port
                else:
                    return server
            elif ':' in hostpart:
                return server
            else:
                hostpart += ':%d' % port
            return urlunsplit((parts.scheme, userinfo + hostpart, parts.path, parts.query, parts.fragment))
        except Exception:
            printExc()
            return server

    @staticmethod
    def _sameHostRedirect(initial, final):
        try:
            initialParts = urlsplit(initial)
            finalParts = urlsplit(final)
            if (initialParts.hostname or '').lower() != (finalParts.hostname or '').lower():
                return False
            return finalParts.scheme == initialParts.scheme or finalParts.scheme == 'https'
        except Exception:
            return False

    def getMainUrl(self):
        return self._server()

    def getFullUrl(self, url, currUrl=None):
        if url.startswith(('http://', 'https://')):
            return url
        return self._server() + '/' + url.lstrip('/')

    def _authHeader(self, token=''):
        header = 'MediaBrowser Client="E2iPlayer", Device="Enigma2", DeviceId="e2iplayer-jellyfin", Version="1.0.0"'
        if token:
            header += ', Token="%s"' % token
        return header

    def _request(self, path, post=None, embyHeader=False):
        """-> (HTTP status or 0 when the server did not answer, decoded JSON or None)"""
        params = dict(self.defaultParams)
        params['header'] = dict(self.HEADER, Accept='application/json')
        params['ignore_http_code_ranges'] = [(400, 599)]
        params['timeout'] = 15
        auth = self._authHeader(self.token)
        params['header']['Authorization'] = auth
        if embyHeader:  # Jellyfin < 10.9 / Emby only read this one
            params['header']['X-Emby-Authorization'] = auth
        if post is not None:
            params['header']['Content-Type'] = 'application/json'
            params['raw_post_data'] = True
            post = json_dumps(post)
        self.cm.meta = {}
        sts, data = self.cm.getPage(self.getFullUrl(path), params, post)
        meta = getattr(data, 'meta', None) or self.cm.meta or {}
        self.lastUrl = ensure_str(meta.get('url') or '')
        try:
            code = int(meta.get('status_code') or 0)
        except Exception:
            code = 0
        if code == 0 and sts and data:
            code = 200
        obj = None
        if data:
            try:
                obj = json_loads(ensure_str(data))
            except Exception:
                printDBG('Jellyfin._request no JSON from %s (HTTP %s)' % (path, code))
        return code, obj

    def _json(self, path, post=None):
        code, obj = self._request(path, post)
        if code == 401 and self.token and not path.startswith('/Users/AuthenticateByName'):
            self.token = ''  # token removed on the server (Dashboard -> API keys / devices) - log in again
            if self._getToken():
                code, obj = self._request(path, post)
        return obj

    def _needLogin(self):
        if not self._server():
            SetIPTVPlayerLastHostError(_('Enter the address of your Jellyfin server in the host settings (e.g. http://192.168.1.10:8096).'))
            return True
        if not self._getToken():
            SetIPTVPlayerLastHostError(self.loginError)
            return True
        return False

    def _getToken(self):
        login = ensure_str(config.plugins.iptvplayer.jellyfin_login.value).strip()
        password = ensure_str(config.plugins.iptvplayer.jellyfin_password.value)
        apiKey = ensure_str(config.plugins.iptvplayer.jellyfin_apikey.value).strip()
        if not login and not apiKey:
            self.loginError = _('Enter the user name of your Jellyfin server in the host settings.')
            return ''
        try:
            insecureHttp = urlsplit(self._server()).scheme.lower() == 'http'
        except ValueError:
            self.loginError = _('The Jellyfin server address %s is invalid. Check brackets, especially in an IPv6 address.') % self._server()
            return ''
        if insecureHttp and not config.plugins.iptvplayer.jellyfin_allow_http.value:
            self.loginError = _('The Jellyfin address uses unencrypted HTTP. Use an HTTPS address or enable "Allow unencrypted HTTP" in the host settings only when this server is in your trusted home network.')
            return ''
        if self.token and self.loginFor == (self._configServer(), login, password, apiKey):
            return self.token
        self.token = ''
        self.userId = ''
        self.loginFor = (self._configServer(), login, password, apiKey)
        self.baseFix = None

        # is there a Jellyfin server at this address at all
        code, info = self._request('/System/Info/Public')
        if not isinstance(info, dict) and not self._hasExplicitPort(self._server()):
            # "192.168.1.10" without the port - try the Jellyfin default 8096, also when port 80 answers with another service
            withPort = self._withDefaultPort(self._server())
            if withPort != self._server():
                self.baseFix = (self._configServer(), withPort)
                code, info = self._request('/System/Info/Public')
                if not isinstance(info, dict):
                    self.baseFix = None
        if isinstance(info, dict) and self.lastUrl.endswith('/System/Info/Public'):
            # http -> https redirect (reverse proxy): log in at the final address, a redirected POST turns into GET.
            # Only the same host is trusted - another address has to be configured explicitly, or it would receive the credentials.
            final = self.lastUrl[:-len('/System/Info/Public')].rstrip('/')
            if final != self._server():
                if self._sameHostRedirect(self._server(), final):
                    self.baseFix = (self.loginFor[0], final)
                else:
                    self.loginError = _('The Jellyfin server redirects to another address (%s). For security enter the final HTTPS address in the host settings yourself.') % final
                    return ''
        if not isinstance(info, dict):
            if code == 0:
                self.loginError = _('No answer from the Jellyfin server at %s. Check the IP address and port (default 8096) in the host settings and if the server is running.') % self._server()
            else:
                self.loginError = _('The address %s does not lead to a Jellyfin server (HTTP %s). Enter the address in the form http://192.168.1.10:8096') % (self._server(), code)
            return ''
        printDBG('Jellyfin server %s version %s' % (info.get('ServerName', ''), info.get('Version', '')))

        if apiKey:
            return self._getTokenApiKey(apiKey, login)

        body = {'Username': login, 'Pw': password}
        code, data = self._request('/Users/AuthenticateByName', body)
        if not (isinstance(data, dict) and data.get('AccessToken')) and code in (400, 401, 0):
            code, data = self._request('/Users/AuthenticateByName', body, embyHeader=True)
        if isinstance(data, dict) and data.get('AccessToken') and data.get('User', {}).get('Id'):
            self.token = ensure_str(data['AccessToken'])
            self.userId = ensure_str(data['User']['Id'])
            self.loginError = ''
        elif code == 401:
            self.loginError = _('Jellyfin: wrong user name or password (the user name is the login of the Jellyfin user, not the display name).')
        else:
            self.loginError = _('Login to the Jellyfin server %s failed (HTTP %s).') % (self._server(), code)
        printDBG('Jellyfin._getToken -> %s (HTTP %s)' % (bool(self.token), code))
        return self.token

    def _getTokenApiKey(self, apiKey, login):
        # an API key (Dashboard -> API Keys) belongs to no user: the libraries are those of the user
        # from the user name field, without it of the first administrator
        self.token = apiKey
        code, users = self._request('/Users')
        if not isinstance(users, list) or not users:
            self.token = ''
            if code == 401:
                self.loginError = _('Jellyfin: the API key is not valid (Dashboard -> API Keys).')
            else:
                self.loginError = _('Jellyfin: no user list with the API key (HTTP %s).') % code
            return ''
        user = None
        if login:
            user = next((u for u in users if ensure_str(u.get('Name') or '').lower() == login.lower()), None)
            if not user:
                self.token = ''
                self.loginError = _('Jellyfin: there is no user "%s" on the server.') % login
                return ''
        if not user:
            user = next((u for u in users if (u.get('Policy') or {}).get('IsAdministrator')), users[0])
        self.userId = ensure_str(user.get('Id') or '')
        if not self.userId:
            self.token = ''
            return ''
        self.loginError = ''
        printDBG('Jellyfin._getTokenApiKey -> user %s' % ensure_str(user.get('Name') or ''))
        return self.token

    def _queryItems(self, path, params):
        query = '&'.join('%s=%s' % (k, urllib_quote(str(v))) for k, v in sorted(params.items()) if v not in ('', None))
        data = self._json('%s?%s' % (path, query))
        if isinstance(data, dict):
            return data.get('Items') or [], int(data.get('TotalRecordCount') or 0)
        return [], 0

    def _items(self, params):
        return self._queryItems('/Users/%s/Items' % self.userId, params)

    def _playlistItems(self, playlistId, params):
        params = dict(params)
        params.pop('ParentId', None)
        params['userId'] = self.userId
        return self._queryItems('/Playlists/%s/Items' % urllib_quote(str(playlistId)), params)

    def _authenticatedUrl(self, url):
        # covers and streams authorize with a header, not with a token in the URL that favourites would keep
        return strwithmeta(url, {'Authorization': self._authHeader(self.token), 'User-Agent': self.HEADER.get('User-Agent', '')})

    def _icon(self, item):
        if item.get('ImageTags', {}).get('Primary'):
            return self._authenticatedUrl(self.getFullUrl('/Items/%s/Images/Primary?maxWidth=300&quality=90' % item['Id']))
        series = item.get('SeriesId') or item.get('ParentThumbItemId') or ''
        if series:
            return self._authenticatedUrl(self.getFullUrl('/Items/%s/Images/Primary?maxWidth=300&quality=90' % series))
        return ''

    def _desc(self, item):
        rows = []
        year = item.get('ProductionYear')
        if year:
            rows.append(str(year))
        ticks = item.get('RunTimeTicks') or 0
        try:
            mins = int(ticks) // 600000000
            if mins:
                rows.append('%d min' % mins)
        except Exception:
            pass
        rating = item.get('CommunityRating')
        if rating:
            rows.append('★ %.1f' % rating)
        overview = ensure_str(item.get('Overview') or '')
        return ('  '.join(rows) + '[/br]' if rows else '') + overview

    def _episodeTitle(self, item):
        season = item.get('ParentIndexNumber')
        episode = item.get('IndexNumber')
        if season is not None and episode is not None:
            sxexx = formatSxxExx(season, episode)
            series = ensure_str(item.get('SeriesName') or '')
            name = ensure_str(item.get('Name') or '')
            return ' - '.join(x for x in (series, sxexx, name) if x)
        return ensure_str(item.get('Name') or '')

    def _addItem(self, cItem, item):
        itype = item.get('Type', '')
        params = dict(cItem)
        params.pop('page', None)  # a child folder starts at its own first page, not at the library page it was found on
        params['item_id'] = ensure_str(item.get('Id', ''))
        params['icon'] = self._icon(item)
        params['desc'] = self._desc(item)
        if itype in self.VIDEO_TYPES:
            title = self._episodeTitle(item) if itype == 'Episode' else ensure_str(item.get('Name') or '')
            year = item.get('ProductionYear')
            if itype == 'Movie' and year and '(%s)' % year not in title:
                title = '%s (%s)' % (title, year)
            params.update({'type': 'video', 'title': title, 'good_for_fav': True})
            self.addVideo(params)
        elif itype in self.AUDIO_TYPES:
            params.update({'type': 'audio', 'title': ensure_str(item.get('Name') or ''), 'good_for_fav': True})
            self.addAudio(params)
        elif itype in self.FOLDER_TYPES:
            title = ensure_str(item.get('Name') or '')
            count = item.get('ChildCount')
            if count:
                title = '%s (%s)' % (title, count)
            params.update({'category': 'list_items', 'title': title, 'good_for_fav': itype in ('Series', 'Season'), 'is_playlist': itype == 'Playlist'})
            self.addDir(params)

    ###################################################
    # login
    ###################################################
    ###################################################
    # listing
    ###################################################
    def listMain(self, cItem):
        printDBG('Jellyfin.listMain')
        if self._needLogin():
            # a row with the reason - with the search rows below the host error alone would not be shown
            msg = self.loginError or _('Enter the address of your Jellyfin server in the host settings (e.g. http://192.168.1.10:8096).')
            self.addMarker({'title': msg, 'desc': msg})
            return False
        data = self._json('/Users/%s/Views' % self.userId)
        items = (data or {}).get('Items', [])
        if not items:
            msg = _('Jellyfin: the user has no libraries or no access to them (Dashboard -> Users -> Access).')
            self.addMarker({'title': msg, 'desc': msg})
        for item in items:
            params = dict(cItem)
            params.update({'category': 'list_items', 'title': ensure_str(item.get('Name', '')),
                           'item_id': ensure_str(item.get('Id', '')), 'icon': self._icon(item), 'desc': ''})
            self.addDir(params)
        return True

    def listItems(self, cItem):
        printDBG('Jellyfin.listItems [%s]' % cItem.get('item_id', ''))
        if self._needLogin():
            return
        try:
            page = max(1, int(cItem.get('page', 1) or 1))
        except (TypeError, ValueError):
            page = 1
        query = {'ParentId': cItem.get('item_id', ''), 'StartIndex': (page - 1) * self.PAGE_SIZE, 'Limit': self.PAGE_SIZE, 'Fields': 'Overview'}
        if cItem.get('is_playlist'):
            # the playlist endpoint keeps the user's own order; SortBy would reorder it alphabetically
            items, total = self._playlistItems(cItem.get('item_id', ''), query)
        else:
            query['SortBy'] = 'SortName'
            items, total = self._items(query)
        for item in items:
            self._addItem(cItem, item)
        if total > page * self.PAGE_SIZE:
            params = dict(cItem)
            params.update({'title': _('Next page'), 'page': page + 1})
            self.addDir(params)

    def listSearchResult(self, cItem, searchPattern, searchType):
        printDBG('Jellyfin.listSearchResult [%s]' % searchPattern)
        if self._needLogin():
            return
        types = {'movie': 'Movie', 'series': 'Episode', 'music': 'Audio'}.get((ensure_str(searchType) or "").lower(), 'Movie,Episode,Video,Audio')
        try:
            page = max(1, int(cItem.get('page', 1) or 1))
        except (TypeError, ValueError):
            page = 1
        items, total = self._items({'searchTerm': searchPattern, 'Recursive': 'true', 'IncludeItemTypes': types,
                                    'StartIndex': (page - 1) * self.PAGE_SIZE, 'Limit': self.PAGE_SIZE, 'Fields': 'Overview'})
        for item in items:
            self._addItem(cItem, item)
        if total > page * self.PAGE_SIZE:
            params = dict(cItem)
            params.update({'category': 'search_next_page', 'title': _('Next page'), 'page': page + 1, 'search_item': False, 'name': 'category'})
            self.addDir(params)

    ###################################################
    # playback
    ###################################################
    def _playerNeedsTokenInUrl(self):
        # mini / standard hand Enigma2 only the URL text. External players and the buffering downloader
        # understand the Authorization metadata; use it wherever possible and keep the token out of the URL.
        try:
            from Plugins.Extensions.IPTVPlayer.components.iptvconfigmenu import GetMoviePlayer
            from Plugins.Extensions.IPTVPlayer.tools.iptvtools import CMoviePlayerPerHost
            active = CMoviePlayerPerHost('jellyfin').activePlayer
            if active.get('buffering') is True:
                return False
            player = active.get('player') or GetMoviePlayer(False)
            return getattr(player, 'value', '') in ('mini', 'standard')
        except Exception:
            printExc()
            return True  # a receiver without the external players is the common case - playback beats hiding a transient URL

    def getLinksForVideo(self, cItem):
        printDBG('Jellyfin.getLinksForVideo [%s]' % cItem.get('item_id', ''))
        if not self._needLogin() and cItem.get('item_id'):
            kind = 'Audio' if cItem.get('type') == 'audio' else 'Videos'
            url = self.getFullUrl('/%s/%s/stream?static=true' % (kind, cItem['item_id']))
            if self._playerNeedsTokenInUrl():
                url += '&ApiKey=%s' % urllib_quote(self.token)
            url = self._authenticatedUrl(url)
            return [{'name': 'Jellyfin', 'url': url, 'need_resolve': 0}]
        return []

    def getVideoLinks(self, videoUrl):
        return [{'name': 'Jellyfin', 'url': videoUrl, 'need_resolve': 0}]

    def getArticleContent(self, cItem):
        printDBG('Jellyfin.getArticleContent [%s]' % cItem.get('item_id', ''))
        retData = {'title': cItem.get('title', ''), 'text': cItem.get('desc', ''), 'images': [], 'other_info': {}}
        retList = [retData]
        if cItem.get('item_id') and not self._needLogin():
            item = self._json('/Users/%s/Items/%s' % (self.userId, cItem['item_id']))
            if isinstance(item, dict):
                retData['text'] = ensure_str(item.get('Overview') or retData['text'])
                icon = self._icon(item)
                if icon:
                    retData['images'].append({'title': '', 'url': icon})
                other = {}
                for key, label in (('ProductionYear', _('Year')), ('OfficialRating', _('Rating')), ('CommunityRating', _('Community rating'))):
                    if item.get(key):
                        other[ensure_str(key).lower()] = ensure_str(item[key])
                genres = item.get('Genres')
                if genres:
                    other['genres'] = ', '.join(ensure_str(g) for g in genres)
                retData['other_info'] = other
        return retList

    def handleService(self, index, refresh=0, searchPattern='', searchType=''):
        printDBG('Jellyfin.handleService start')
        CBaseHostClass.handleService(self, index, refresh, searchPattern, searchType)
        name = self.currItem.get('name', '')
        category = self.currItem.get('category', '')
        printDBG('Jellyfin.handleService name[%s] category[%s]' % (name, category))
        self.currList = []
        if name is None:
            cItem = {'name': 'category'}
            if self.listMain(cItem):
                self.listsTab(self.searchItems(), cItem)
        elif category == 'list_items':
            self.listItems(self.currItem)
        elif category in ('search', 'search_next_page'):
            cItem = dict(self.currItem)
            cItem.update({'search_item': False, 'name': 'category'})
            self.listSearchResult(cItem, searchPattern, searchType)
        elif category == 'search_history':
            self.listsHistory({'name': 'history', 'category': 'search'}, 'desc', _('Type: '))
        else:
            printExc()
        CBaseHostClass.endHandleService(self, index, refresh)


class IPTVHost(CHostBase):

    def __init__(self):
        CHostBase.__init__(self, Jellyfin(), True, [])

    def withArticleContent(self, cItem):
        return cItem.get('type') in ('video', 'audio')
