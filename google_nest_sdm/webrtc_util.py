"""Library with functions for manipulating WebRTC requests/responses."""

from enum import StrEnum


class SDPDirection(StrEnum):
    """SDP direction constants."""

    SENDRECV = "sendrecv"
    SENDONLY = "sendonly"
    RECVONLY = "recvonly"
    INACTIVE = "inactive"


class SDPMediaKind(StrEnum):
    """SDP media kind constants."""

    AUDIO = "audio"
    VIDEO = "video"
    APPLICATION = "application"


def _get_media_direction(sdp: str, kind: SDPMediaKind) -> SDPDirection | None:
    """Retrieves the direction of media tracks from the SDP based on the kind (audio/video)."""

    # Track if we are in the desired media section
    in_media_section = False

    for line in sdp.split("\r\n"):
        # Check if the line is a media description line
        if line.startswith("m="):
            in_media_section = line.startswith(f"m={kind}")
        # If we're in the desired media section, check for direction
        if in_media_section and line.startswith("a="):
            for direction in SDPDirection:
                if line.startswith(f"a={direction}"):
                    return direction
    return None


def _update_direction_in_answer(
    answer_sdp: str,
    kind: SDPMediaKind,
    old_direction: SDPDirection,
    new_direction: SDPDirection,
) -> str:
    """Updates the direction of a specific media track in the SDP answer if it matches a certain direction."""

    # Update the SDP
    updated_sdp_lines = []
    in_media_section = False
    for line in answer_sdp.split("\r\n"):
        if line.startswith("m="):
            in_media_section = line.startswith(f"m={kind}")
        if in_media_section and line.startswith("a="):
            # Update the direction line if it matches the kind
            if line.startswith(f"a={old_direction}"):
                updated_sdp_lines.append(
                    line.replace(f"a={old_direction}", f"a={new_direction}")
                )
                continue
        updated_sdp_lines.append(line)
    return "\r\n".join(updated_sdp_lines)


def _add_foundation_to_candidates(sdp: str) -> str:
    """Adds a foundation value to all ICE candidates in the SDP if it does not already exist."""

    updated_sdp_lines = []
    index = 1
    for line in sdp.split("\r\n"):
        if line.startswith("a=candidate: "):
            updated_sdp_lines.append(
                line.replace("a=candidate: ", f"a=candidate:{index} ")
            )
            index += 1
            continue
        updated_sdp_lines.append(line)
    return "\r\n".join(updated_sdp_lines)


def fix_sdp_offer(offer_sdp: str) -> str:
    """Fix the offer SDP which is rejected by the Google SDM API.

    The ``GenerateWebRtcStream`` command validates that the offer SDP uses
    CRLF (``\\r\\n``) line endings and ends with a trailing CRLF, as required by
    the SDP grammar (RFC 8866 section 5). Chromium >= 143 may emit an offer
    whose final line is not CRLF-terminated, which the API rejects with HTTP
    400 ``INVALID_ARGUMENT``: "Invalid offer SDP: Offer must ends with CRLF
    (0x0d0a)".

    Normalize any ``\\r\\n``, lone ``\\n`` or stray ``\\r`` line endings to CRLF
    and guarantee exactly one trailing CRLF. The offer content is otherwise
    left unchanged, and an already-valid offer is returned unmodified. The
    function is idempotent.
    """
    if not offer_sdp:
        return offer_sdp
    # Normalize every line ending to a single LF first, then re-emit as CRLF so
    # that mixed or bare line endings cannot survive.
    lines = offer_sdp.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    # A well-formed SDP ends with a line terminator, which split() turns into a
    # trailing empty element. Drop it so we neither duplicate nor drop the final
    # CRLF that is appended unconditionally below.
    if lines and lines[-1] == "":
        lines.pop()
    return "\r\n".join(lines) + "\r\n"


def fix_sdp_answer(offer_sdp: str, answer_sdp: str) -> str:
    """Fix the answer SDP which is rejected by the browser

    For both firefox and chromium >= 143
    1. If offer SDP is recvonly, the direction of answer SDP must not be sendrecv.

    For firefox, aiortc, and other strict parsers:
    1. ICE candidates in answer SDP must contain a "foundation" field
       (see https://issuetracker.google.com/issues/575319041).
    """

    if (
        _get_media_direction(sdp=offer_sdp, kind=SDPMediaKind.VIDEO)
        == SDPDirection.RECVONLY
    ):
        answer_sdp = _update_direction_in_answer(
            answer_sdp=answer_sdp,
            kind=SDPMediaKind.VIDEO,
            old_direction=SDPDirection.SENDRECV,
            new_direction=SDPDirection.SENDONLY,
        )
    if (
        _get_media_direction(sdp=offer_sdp, kind=SDPMediaKind.AUDIO)
        == SDPDirection.RECVONLY
    ):
        answer_sdp = _update_direction_in_answer(
            answer_sdp=answer_sdp,
            kind=SDPMediaKind.AUDIO,
            old_direction=SDPDirection.SENDRECV,
            new_direction=SDPDirection.SENDONLY,
        )
    # Workaround for Nest SDM omitting ICE candidate foundation:
    # https://issuetracker.google.com/issues/575319041
    return _add_foundation_to_candidates(answer_sdp)
