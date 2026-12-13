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
#   Playback: /Videos/<id>/stream?static=true&api_key=<token> (direct play of the original file,
#   no transcoding) and /Audio/<id>/stream?static=true for music; the extensionless endpoint answers
#   with the real Content-Type, so it works for mp4 / mkv / ts alike. The token goes into the query,
#   because the player does not send own headers; it never lands in favourites (items carry the item
#   id only, the stream URL is built in getLinksForVideo).
#   Search: searchTerm over the whole server (movies / episodes / videos / audio), 200 rows per page.
# 13.12.2026 - new host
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
###################################################
# FOREIGN import
###################################################
from Components.config import config, ConfigText, getConfigListEntry
###################################################

config.plugins.iptvplayer.jellyfin_server = ConfigText(default='', fixed_size=False)
config.plugins.iptvplayer.jellyfin_login = ConfigLogin(default='', fixed_size=False)
config.plugins.iptvplayer.jellyfin_password = ConfigSecret(default='', fixed_size=False)


def GetConfigList():
    return [getConfigListEntry(_("Server (e.g. http://192.168.1.10:8096):"), config.plugins.iptvplayer.jellyfin_server),
            getConfigListEntry(_("User name:"), config.plugins.iptvplayer.jellyfin_login),
            getConfigListEntry(_("Password:"), config.plugins.iptvplayer.jellyfin_password)]


def gettytul():
    return 'Jellyfin'


class Jellyfin(CBaseHostClass):

    PAGE_SIZE = 200
    VIDEO_TYPES = ('Movie', 'Episode', 'Video', 'MusicVideo')
    AUDIO_TYPES = ('Audio',)
    FOLDER_TYPES = ('Folder', 'BoxSet', 'Series', 'Season', 'CollectionFolder', 'MusicAlbum', 'MusicArtist')

    def __init__(self):
        CBaseHostClass.__init__(self, {'history': 'jellyfin', 'cookie': 'jellyfin.cookie'})
        self.HEADER = self.cm.getDefaultHeader(browser='chrome')
        self.defaultParams = {'header': self.HEADER, 'with_metadata': True}
        self.token = ''
        self.userId = ''
        self.loginFor = None
        self.loginError = ''
        self.DEFAULT_ICON_URL = ''

    ###################################################
    # helpers
    ###################################################
    def _server(self):
        server = ensure_str(config.plugins.iptvplayer.jellyfin_server.value).strip().rstrip('/')
        if server and '://' not in server:
            server = 'http://' + server
        return server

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

    def _json(self, path, post=None):
        params = dict(self.defaultParams)
        params['header'] = dict(self.HEADER, Accept='application/json')
        params['ignore_http_code_ranges'] = [(400, 499)]
        if self.token:
            params['header']['Authorization'] = self._authHeader(self.token)
        else:
            params['header']['Authorization'] = self._authHeader()
        if post is not None:
            params['header']['Content-Type'] = 'application/json'
            params['raw_post_data'] = True
            post = json_dumps(post)
        sts, data = self.cm.getPage(self.getFullUrl(path), params, post)
        if not data:
            return None
        try:
            return json_loads(ensure_str(data))
        except Exception:
            printDBG('Jellyfin._json no JSON from %s' % path)
        return None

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
        if not login:
            self.loginError = _('Enter the user name of your Jellyfin server in the host settings.')
            return ''
        if self.token and self.loginFor == (self._server(), login, password):
            return self.token
        self.token = ''
        self.userId = ''
        self.loginFor = (self._server(), login, password)
        data = self._json('/Users/AuthenticateByName', {'Username': login, 'Pw': password})
        if isinstance(data, dict) and data.get('AccessToken') and data.get('User', {}).get('Id'):
            self.token = ensure_str(data['AccessToken'])
            self.userId = ensure_str(data['User']['Id'])
            self.loginError = ''
        else:
            self.loginError = _('Login to the Jellyfin server failed. Please check the server address, user name and password.')
        printDBG('Jellyfin._getToken -> %s' % bool(self.token))
        return self.token

    def _items(self, params):
        query = '&'.join('%s=%s' % (k, urllib_quote(str(v))) for k, v in sorted(params.items()) if v not in ('', None))
        data = self._json('/Users/%s/Items?%s' % (self.userId, query))
        if isinstance(data, dict):
            return data.get('Items') or [], int(data.get('TotalRecordCount') or 0)
        return [], 0

    def _icon(self, item):
        if item.get('ImageTags', {}).get('Primary'):
            return self.getFullUrl('/Items/%s/Images/Primary?maxWidth=300&quality=90&api_key=%s' % (item['Id'], self.token))
        series = item.get('SeriesId') or item.get('ParentThumbItemId') or ''
        if series:
            return self.getFullUrl('/Items/%s/Images/Primary?maxWidth=300&quality=90&api_key=%s' % (series, self.token))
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
        params['item_id'] = ensure_str(item.get('Id', ''))
        params['icon'] = self._icon(item)
        params['desc'] = self._desc(item)
        if itype in self.VIDEO_TYPES:
            title = self._episodeTitle(item) if itype == 'Episode' else ensure_str(item.get('Name') or '')
            year = item.get('ProductionYear')
            if itype == 'Movie' and year:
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
            params.update({'category': 'list_items', 'title': title, 'good_for_fav': itype in ('Series', 'Season')})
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
            return
        data = self._json('/Users/%s/Views' % self.userId)
        for item in (data or {}).get('Items', []):
            params = dict(cItem)
            params.update({'category': 'list_items', 'title': ensure_str(item.get('Name', '')),
                           'item_id': ensure_str(item.get('Id', '')), 'icon': self._icon(item), 'desc': ''})
            self.addDir(params)

    def listItems(self, cItem):
        printDBG('Jellyfin.listItems [%s]' % cItem.get('item_id', ''))
        if self._needLogin():
            return
        try:
            page = max(1, int(cItem.get('page', 1) or 1))
        except (TypeError, ValueError):
            page = 1
        items, total = self._items({'ParentId': cItem.get('item_id', ''), 'SortBy': 'SortName', 'StartIndex': (page - 1) * self.PAGE_SIZE, 'Limit': self.PAGE_SIZE})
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
        items, total = self._items({'searchTerm': searchPattern, 'Recursive': 'true', 'IncludeItemTypes': types,
                                    'Limit': 50, 'Fields': 'Overview'})
        for item in items:
            self._addItem(cItem, item)

    ###################################################
    # playback
    ###################################################
    def getLinksForVideo(self, cItem):
        printDBG('Jellyfin.getLinksForVideo [%s]' % cItem.get('item_id', ''))
        if not self._needLogin() and cItem.get('item_id'):
            kind = 'Audio' if cItem.get('type') == 'audio' else 'Videos'
            url = self.getFullUrl('/%s/%s/stream?static=true&api_key=%s' % (kind, cItem['item_id'], urllib_quote(self.token)))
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
            self.listMain(cItem)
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
