from packaging.version import InvalidVersion, Version
from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .constants import PROJECT_LATEST_RELEASE_URL, PROJECT_VERSION

REQUEST_TIMEOUT_MS = 8000


class AppChecker(QObject):
    internet_checked = Signal(bool)
    update_checked = Signal(bool)
    update_check_failed = Signal()  # network/server problem, NOT "no update"

    def __init__(self):
        super().__init__()
        self.manager = QNetworkAccessManager(self)
        self.latest_version = ""  # filled by the last successful update check

    # ------------------------------------------------------------ update check

    def check_for_update(self) -> None:
        request = QNetworkRequest(QUrl(PROJECT_LATEST_RELEASE_URL))

        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
        )
        request.setTransferTimeout(REQUEST_TIMEOUT_MS)

        reply = self.manager.get(request)
        reply.finished.connect(lambda: self._handle_update_response(reply))

    def _handle_update_response(self, reply: QNetworkReply) -> None:
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self.update_check_failed.emit()
            reply.deleteLater()
            return

        final_url = reply.url().toString()
        latest_tag = final_url.rstrip("/").split("/")[-1]
        latest_version = latest_tag.lstrip("v")

        try:
            result = Version(latest_version) > Version(PROJECT_VERSION)
            self.latest_version = latest_version
        except InvalidVersion:
            result = False

        self.update_checked.emit(result)
        reply.deleteLater()

    # ------------------------------------------------------------ internet check

    def check_for_internet(self) -> None:
        request = QNetworkRequest(QUrl("https://www.google.com"))
        request.setTransferTimeout(REQUEST_TIMEOUT_MS)

        reply = self.manager.head(request)
        reply.finished.connect(lambda: self._handle_internet_response(reply))

    def _handle_internet_response(self, reply: QNetworkReply) -> None:
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self.internet_checked.emit(False)
            reply.deleteLater()
            return

        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        self.internet_checked.emit(status == 200)
        reply.deleteLater()
