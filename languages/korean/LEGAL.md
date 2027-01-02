# Smart Citizen — 법적 고지 및 규정 준수

이 페이지는 Smart Citizen의 모든 법적, 라이선스, 데이터 처리 관련 공개 사항을 한곳에 모아 놓았습니다. 여기 내용이 실행 파일 옆에 제공되는 `LICENSE` 또는 `NOTICE` 파일과 충돌하는 경우, 해당 파일이 우선합니다.

## Star Citizen / Cloud Imperium 감사의 말

Smart Citizen은 Star Citizen을 위한 **비공식 커뮤니티 도구**입니다. Cloud Imperium Games(CIG)나 Roberts Space Industries(RSI)에 의해 개발, 승인, 후원되거나 이들과 제휴하지 않았습니다. Smart Citizen은 팬이 만든 콘텐츠와 도구에 대한 CIG의 "Made by the Community" 지침 범위 안에 있습니다.

**Star Citizen®**, **Roberts Space Industries®**, **Cloud Imperium®**는 Cloud Imperium Rights LLC와 Cloud Imperium Rights Ltd.의 등록 상표입니다. `Data.p4k`의 내용, 함선 및 부품 모델, 아이템 이름, 임무 텍스트, 설정 자료를 포함한 모든 Star Citizen 게임 데이터는 Cloud Imperium Rights LLC의 지적 재산입니다.

오버레이가 보여 주는 함선 이미지, 제조사 로고, aUEC 기호(*번들로 포함된 타사 소프트웨어* 참조)를 제외하면, Smart Citizen은 어떠한 CIG 또는 RSI 콘텐츠도 재배포하지 않습니다. 이 앱은 로컬 컴퓨터에 있는 **본인의 라이선스가 있는 Star Citizen 설치본**에서 파일을 읽고, 사용자가 사용자 지정한 텍스트를 동일한 설치본에 다시 씁니다. CIG 소유 콘텐츠는 Smart Citizen을 통해 컴퓨터 밖으로 나가지 않습니다.

## Smart Citizen 라이선스

Smart Citizen은 **Apache License, Version 2.0**에 따라 라이선스가 부여된 오픈 소스 소프트웨어입니다. 라이선스 사본은 [apache.org/licenses/LICENSE-2.0](https://www.apache.org/licenses/LICENSE-2.0)에서 확인할 수 있습니다. 전체 라이선스 텍스트는 실행 파일 옆의 `LICENSE` 파일에 포함되어 있으며, 소스 코드는 [GitHub 저장소](https://github.com/Osiris-DevWorks/smart-citizen)에서 제공됩니다.

관련 법률에서 요구하거나 서면으로 합의하지 않는 한, 이 라이선스에 따라 배포되는 소프트웨어는 명시적이든 묵시적이든 **어떠한 종류의 보증이나 조건 없이 "있는 그대로" 제공됩니다**. 권한과 제한 사항에 대한 구체적인 내용은 라이선스를 참조하세요.

## 번들로 포함된 타사 소프트웨어

Smart Citizen은 설치 프로그램 안에 다음 타사 소프트웨어를 포함하여 제공합니다. 각각의 전체 저작권 표시는 실행 파일 옆의 `NOTICE` 파일에 있습니다.

- **unp4k / unforge** — `assets/unp4k/`에 `unp4k.exe`와 `unforge.exe`로 포함되어 있습니다. Osiris DevWorks는 병렬 추출 및 성능 개선이 더해진, 원본 [dolkensp/unp4k](https://github.com/dolkensp/unp4k) 프로젝트의 자체 포크([odw-fast-unp4k](https://github.com/Osiris-DevWorks/odw-fast-unp4k))를 제공합니다. `Data.p4k`를 압축 해제하고 DataForge 엔터티 파일을 XML로 변환하는 데 사용됩니다. **MIT 라이선스**에 따라 라이선스가 부여됩니다.
- **PyQt6** — Riverbank Computing의 UI 프레임워크입니다. 비상업적 배포에는 **GNU General Public License v3(GPL-3.0)**에 따라 사용되며, Riverbank로부터 상업용 라이선스도 제공됩니다. Smart Citizen은 무료 오픈 소스 커뮤니티 도구이며 GPL-3.0 조건에 해당합니다.
- **lxml** — lxml.de의 XML 파싱 라이브러리입니다. **BSD-3-Clause 라이선스**에 따라 사용됩니다.
- **grpcio** — gRPC Authors의 gRPC 라이브러리입니다. **Apache License 2.0**에 따라, 켰을 때 게임 자체의 텔레메트리에만 사용됩니다.
- **오버레이 테마 글꼴**: Audiowide, Cinzel, Exo 2, Jura, Krona One, Michroma, Orbitron, Oswald, Rajdhani, Russo One, Teko. 함선 제조사 테마용으로 `assets/fonts/makers/`에 포함되어 있습니다. 모두 **SIL Open Font License 1.1**이며 라이선스 전문이 옆에 있습니다. 이 테마들이 보여 주는 제조사 이름과 로고는 Cloud Imperium Rights LLC의 Star Citizen 상표이며 팬 콘텐츠로 사용됩니다.
- **segno** — Lars Heuer의 QR 코드 라이브러리입니다. **BSD 3-Clause 라이선스**에 따라, 오버레이 탭의 태블릿 보기 QR 코드를 그리는 데만 사용됩니다.
- **PyAV**와 **FFmpeg**(x264 포함) — PyAV 프로젝트와 FFmpeg 및 x264 개발자의 동영상 라이브러리. PyAV는 **BSD 3-Clause 라이선스**, FFmpeg와 x264는 **GNU General Public License v2 이상**으로, Citizen Guard의 화면 클립을 쓰는 데에만 사용합니다.
- **함선 상면도**: 오버레이의 함선 탭이 실드 표시 안에 그리는, 위에서 본 각 함선의 이미지로, `assets/ship_tops/`에 번들되어 있습니다. 함선 렌더는 [Starjump Fleetviewer](https://hangar.link/fleet/canvas)의 호의로 Osiris DevWorks의 Battlestations를 통해 제공됩니다. 함선 자체는 Cloud Imperium Rights LLC의 Star Citizen 콘텐츠이며, 여기서는 팬 콘텐츠로 사용됩니다.
- **aUEC 기호**: 게임 자체의 화폐 기호로, 오버레이의 수익 탭에 표시됩니다. Cloud Imperium Rights LLC의 Star Citizen 콘텐츠이며, 여기서는 팬 콘텐츠로 사용됩니다.
- **Safe Citizen 음성**: `assets/sounds/safe_citizen/`에 번들된 음성 경고로, hexgrad의 음성 합성 모델 Kokoro(UK 여성, UK 남성, US 여성 음성, **Apache License 2.0**에 따라 사용)와 Supertone의 음성 합성 모델 Supertonic(US 남성 음성, **OpenRAIL-M 라이선스**에 따라 사용)으로 미리 만들었습니다. Smart Citizen은 녹음을 재생할 뿐 어느 모델도 번들하지 않습니다.

Python 표준 라이브러리와 PyInstaller가 번들로 포함하는 기타 런타임 종속성은 자체 라이선스를 가지고 있습니다. [docs.python.org/3/license.html](https://docs.python.org/3/license.html)의 Python Software Foundation 라이선스를 참조하세요.

## 개인정보 및 데이터 처리

Smart Citizen은 **로컬 데스크톱 애플리케이션**입니다. 편집 내용, `user.ini`, `base.ini`, 사용자 지정 내용, 또는 컴퓨터의 다른 어떤 콘텐츠도 Osiris DevWorks나 제3자가 운영하는 서버로 전송하지 않습니다.

### 컴퓨터에 남는 것

모든 것입니다. 현지화 편집 내용, 백업, 애플리케이션 설정, DataForge 캐시는 오직 로컬 디스크에만 존재합니다:

- **설정** — 기본 설치에서는 `HKEY_CURRENT_USER\Software\Osiris DevWorks\Smart Citizen` 아래의 Windows 레지스트리, 휴대용 버전에서는 실행 파일 옆의 `config.json`.
- **사용자 편집 내용 + 백업** — 기본적으로 `Documents\Smart Citizen\{채널}\`(설정 탭에서 사용자 지정 가능; 휴대용 버전은 대신 `<실행 파일 디렉터리>\data\`를 사용).
- **DataForge XML 캐시** — `%LOCALAPPDATA%\Smart Citizen\{채널}\cache\dataforge\`.
- **충돌 덤프 + 수동 로그 내보내기** — `Documents\Smart Citizen\logs\`(또는 휴대용 버전에서 동일한 위치). 앱이 충돌하거나 로그 탭에서 *내보내기*를 클릭할 때만 작성됩니다.
- **Smart Sync** — 켰을 때만. Smart Citizen은 보유한 설계도, 문자열 편집, 설정을 설정 탭에서 고른 폴더에 쓰고, 다른 PC의 파일을 그 폴더에서 읽습니다. 그 폴더가 클라우드 폴더(OneDrive, Dropbox, Google Drive)라면 파일은 그 서비스가 복사하며, Smart Citizen 자체는 아무것도 보내지 않습니다.

### 네트워크로 전송되는 것

Smart Citizen은 다음 여덟 가지 상황에서만 외부로 나가는 네트워크 요청을 보냅니다:

- **업데이트 확인** — 설치된 버전을 최신 GitHub 릴리스와 비교하기 위해 약 6시간마다 `api.github.com/repos/Osiris-DevWorks/smart-citizen/releases/latest`로 작은 인증 없는 요청을 보냅니다. 릴리스 메타데이터(태그 이름, 릴리스 URL)만 반환되며, Smart Citizen 상태는 전송되지 않습니다.
- **언어 다운로드** — 영어가 아닌 언어로 전환하면, Smart Citizen이 구성된 URL에서 해당 언어의 커뮤니티 번역 `global.ini`를 다운로드합니다(기본값은 [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization) GitHub 저장소). 다운로드는 로컬에 캐시되며, 컴퓨터에서 아무것도 전송되지 않습니다.
- **사용자 구성 원격 소스** — 설정 탭에서 `http(s)://` URL을 가리키는 데이터 소스를 구성한 경우, Smart Citizen은 소스 파일을 새로 고칠 때 해당 URL을 가져옵니다. 기본 설정에서는 이는 `global` 소스의 GitHub-raw URL 형태에만 적용되며, v1.0부터 표준 구성은 대신 로컬 Data.p4k 추출에서 `base.ini`를 읽습니다.
- **SCO 아이템 찾기 상점 목록** — 아이템 찾기 섹션을 켠 상태로 오버레이가 실행되는 동안 Smart Citizen은 [UEX](https://uexcorp.space) API(`api.uexcorp.uk`)에서 상점과 아이템 가격 목록을 최대 12시간마다 내려받습니다. 앱 이름과 버전만 담은 단순한 요청 두 개이며, 컴퓨터의 정보는 전송되지 않습니다. 목록은 로컬에 캐시됩니다. 중지하려면 오버레이 탭에서 아이템 찾기를 끄세요.
- **SCO 상품 탭 가격** — 오버레이가 상품 섹션을 켠 채로 실행되는 동안 Smart Citizen은 [UEX](https://uexcorp.space) API(`api.uexcorp.uk`)에서 상품 가격, 거래 터미널, 함선 적재 크기를 최대 한 시간에 한 번 또는 새로 고침을 누를 때 내려받습니다. 현재 위치를 설정하거나 가까운 순으로 정렬하면 거래 터미널 쌍 사이의 거리도 UEX에 요청하며(쌍마다 작은 요청 하나) 30일 동안 보관합니다. 요청에는 앱 이름과 버전, 터미널 번호만 담기며 잔액, 함선, 위치는 PC에 남습니다. 모든 것은 로컬에 캐시됩니다. 멈추려면 오버레이 탭에서 상품 섹션을 끄세요.
- **SCO 이그제큐티브 격납고 타이머** — 오버레이가 정보 섹션을 켠 채로 실행되는 동안 Smart Citizen은 격납고 타이머 설정을 [exec.xyxyll.com](https://exec.xyxyll.com)(Xyxyll의 이그제큐티브 격납고 타이머, MIT 라이선스)에서 최대 6시간에 한 번 읽습니다. 앱 이름과 버전만 담은 단순한 요청 한 번이며, 컴퓨터의 정보는 전송되지 않습니다. 설정은 로컬에 캐시되며, 위의 세계 시계는 PC의 시계만 사용합니다. 중지하려면 오버레이 탭에서 정보 섹션을 끄세요.
- **Battlestations 계정 연결** — 오버레이 탭에서 **계정 연결**을 클릭한 경우에만. 브라우저에서 Battlestations(`battlestations.osiris-devworks.com`, Osiris DevWorks 제작)가 열리고, Discord로 로그인한 뒤 허용을 누릅니다. Smart Citizen은 Discord 로그인 정보를 보지 않습니다. 그 뒤 Windows 계정으로 암호화된 연결 키를 보관하며, 이 키는 설정 백업이나 Smart Sync에 포함되지 않습니다. 연결된 동안 리졸버는 표시 중인 채굴선에 저장한 로드아웃을 세션마다 함선당 한 번 `api-battlestations.osiris-devworks.com`에 요청합니다. 요청에는 키와 함선 이름만 담깁니다. 오버레이 탭의 **연결 해제** 또는 웹사이트의 연결된 앱에서 키를 삭제할 수 있습니다.
- **함선 탭 로드아웃** — 오버레이가 실행 중이고 함선 탭과 게임 텔레메트리가 켜져 있을 때만. 세션마다 어떤 함선을 처음 조종할 때 Smart Citizen이 `api-battlestations.osiris-devworks.com`에 그 함선의 로드아웃을 요청합니다. 연결되어 있으면 저장한 로드아웃, 아니면 기본 장비입니다. 요청에는 함선 이름만, 연결되어 있으면 연결 키도 담깁니다. 멈추려면 함선 탭을 끄세요.

### Smart Citizen 오버레이

오버레이는 직접 시작하기 전까지 꺼져 있습니다. 실행 중에 읽는 모든 것은 컴퓨터에 남습니다.

- **화면** — 채굴 스캐너 표시 주변의 작은 영역을 캡처해 신호 숫자를 읽습니다. "스캔 영역 설정" 창의 **자동 감지**는 화면 전체에서 숫자를 찾습니다. 캡처는 메모리에서만 읽고 저장하지 않습니다.
- **Game.log** — 받은 설계도와, 수익 탭을 위해 수락하고 완료한 임무, 사고판 것, 보험 청구한 함선을 찾기 위해 Star Citizen의 로그를 읽습니다.
- **Windows** — 어떤 창이 맨 앞에 있는지와 마우스 포인터가 보이는지를 Windows에 물어, 조준하는 동안 서랍이 클릭을 게임으로 통과시키게 합니다. 게임이 어느 화면에 있는지도 묻습니다. 오버레이 탭도 열어 두는 동안 이를 묻고, Star Citizen과 함께로 설정된 **자동 시작**도 게임이 시작되고 종료되는 때를 알기 위해 묻습니다.
- **창 모드** — 오버레이 탭은 게임이 테두리 없음(Borderless)으로 설정되어 있지 않으면 알려 주기 위해 게임 프로필에 저장된 창 모드를 읽습니다.
- **서랍 단축키** — 설정한 경우에만. Star Citizen이 맨 앞에 있을 때 단축키의 키가 눌려 있는지 Windows에 묻고, 눌려 있을 때만 Ctrl, Alt, Shift, Win 키를 묻습니다. 다른 키는 묻지 않으며 입력한 내용을 받지 않습니다.

게임 메모리를 읽거나, 게임에 후킹 또는 인젝션하는 일은 절대 없습니다. **게임 조작 사용**을 켜지 않는 한 게임에 아무것도 보내지 않습니다(아래 참고).

오버레이 탭의 **게임 텔레메트리 사용**은 직접 켜기 전까지 꺼져 있습니다. 켜져 있는 동안 Smart Citizen은 설치된 각 채널의 Star Citizen `user.cfg`에 세 줄을 추가하고(끄면 다시 뺍니다), 오버레이가 실행되는 동안 서랍의 함선, 플레이어, 정보, 수익 탭과 태블릿 보기의 탭을 채우기 위해 게임 자체가 이 PC에서 제공하는 텔레메트리 피드(127.0.0.1, 포트 2942)를 읽습니다. 이 설정만으로는 그 피드를 읽기만 하며 게임에 명령을 보내지 않습니다. **태블릿 보기**가 사용자의 네트워크에 보여 주는 내용을 제외하면, 읽은 내용은 컴퓨터 밖으로 나가지 않습니다. Star Citizen 5.0에서는 연결할 때마다 게임 프로필에서 피드의 암호 문구도 읽어 이 PC의 게임에만 보냅니다. 오버레이 탭에 붙여 넣은 암호 문구는 이 PC의 Smart Citizen 설정에 보관되며, 내보내거나 동기화하지 않습니다.

오버레이 탭의 **수익**은 직접 켜기 전까지 꺼져 있습니다. 세션 중에는 aUEC가 늘거나 줄 때마다, 그리고 사고판 것과 보험 청구한 함선을 기록하고, **완료한 임무 기록**이 켜져 있으면 완료한 임무도 기록합니다. 마지막 세션만 이 PC의 Smart Citizen 설정에 보관됩니다. 내보내거나 동기화하지 않으며, 새 세션을 시작하면 그 세션으로 대체됩니다.

오버레이 탭의 **메모**는 켜기 전까지 꺼져 있습니다. 여기에 쓴 내용과 타이머를 시작한 시각은 이 PC의 Smart Citizen 설정에 보관되고 설정 백업에도 들어갑니다. 동기화되지는 않습니다. 태블릿 보기가 켜져 있는 동안에는 가정 네트워크에서 그 페이지를 여는 모든 기기가 메모를 읽고 바꿀 수 있습니다.

**Safe Citizen**은 태블릿에서 버튼을 탭할 때만 게임에 무언가를 요청합니다. 양자 이동 종료는 게임의 텔레메트리 피드에 게임 자체의 `v_toggle_qdrive_engagement` 동작을, 전원 끄기는 `v_power_set_off`를 탭 한 번에 한 번씩 요청합니다. 텔레메트리나 화면에 보이는 것 때문에 무언가를 보내는 일은 없으며, 키나 다른 입력도 보내지 않습니다. Safe Citizen이 켜져 있는 동안에는 오버레이가 멈춰 있어도(게임 텔레메트리 사용이 켜져 있으면) 텔레메트리 피드를 읽습니다. 사용자의 키를 보여 주기 위해 게임 프로필에 저장된 키 설정(`actionmaps.xml`)을 읽습니다. 차단을 알아채기 위해 비행 중 화면에 설정한 상자를 약 1초마다 캡처하고, PC에서 Windows 자체 문자 인식으로 읽습니다. 이미지는 저장되거나 어디로도 전송되지 않습니다.

**Citizen Guard**는 켜기 전까지 꺼져 있습니다. 켜져 있는 동안 몇 초마다 게임 텔레메트리 포트(127.0.0.1:2942)에 어떤 프로그램이 연결되어 있는지, 각 프로그램의 파일과 서명자와 함께 Windows에 묻고, 텔레메트리 설정을 위해 `user.cfg`와 게임 프로필을 읽습니다. 키 확인이 켜져 있으면 전원, 사출, 자폭에 설정한 키와 조이스틱 버튼이 눌렸는지만 Windows에 묻고 다른 키는 묻지 않습니다. 클립 저장이 켜져 있으면 게임 화면의 마지막 몇 초를 메모리에 보관합니다. 사건, 클립, 신뢰한 프로그램은 이 PC의 `Documents\Smart Citizen\incidents`와 Smart Citizen 설정에 남으며 어디에도 전송되지 않고, CIG 지원 티켓에 무엇을 첨부할지는 당신이 고릅니다. `user.cfg`는 수정이나 끄기를 누를 때만 바꾸고, 프로그램은 프로그램 닫기를 누를 때만 닫습니다.

오버레이 탭의 **게임 조작 사용**은 직접 켜기 전까지 꺼져 있으며, 게임 자체의 옵션에서 **Game Telemetry Actions**도 켜야 합니다. 켜져 있는 동안 랜딩 기어, 문, 전원, 비행 보조, 사격 설정, 착륙 요청, 도킹, 퀀텀 이동 시작 등 함선, 채광, 인양, 1인칭 조작을 오버레이에서 할 수 있습니다. Smart Citizen은 사용자가 조작할 때만 보내고 스스로 보내는 일은 없으며, 게임이 이 PC에서 제공하는 피드로만 보냅니다. 키 입력이나 마우스 입력을 보내지 않으며, 무기 발사, 비상 탈출, 자폭은 할 수 없습니다.

오버레이 탭의 **태블릿 보기**는 켜기 전까지 꺼져 있습니다. 켜져 있고 오버레이가 실행되는 동안 Smart Citizen은 서랍 탭을 이 PC에서(포트 8765 또는 다음 빈 포트) 웹 페이지로 로컬 네트워크의 태블릿, 휴대폰, 다른 PC에만 제공합니다. 이 네트워크의 누구나 페이지를 열어 서랍이 보여 주는 내용(게임 텔레메트리가 켜져 있으면 지갑과 위치도)을 보고 서랍처럼 사용할 수 있습니다. 인터넷으로는 아무것도 나가지 않습니다. **태블릿 보기에서 게임 조작 사용**도 켜지 않는 한 페이지에서 게임 조작을 사용할 수 없으며, 이 설정은 켜기 전까지 꺼져 있습니다. 켜져 있는 동안에는 그 네트워크의 누구나 사용할 수 있습니다.

### Smart Citizen이 **하지 않는** 것

- 어떤 종류의 텔레메트리, 분석, 사용 보고도 하지 않습니다.
- 개인 식별 정보를 수집, 저장, 전송하지 않습니다.
- 백그라운드 데이터 업로드를 하지 않습니다.
- 원격 서버로의 자동 충돌 보고를 하지 않습니다. 충돌 덤프는 `Documents\Smart Citizen\logs\` 아래에 **로컬로만** 작성됩니다. 버그 보고서를 위해 공유하고 싶다면 파일을 직접 복사해 붙여 넣으면 됩니다.
- 계정, 로그인, 원격 신원이 없습니다.

위와 상충되는 동작을 발견하면 [github.com/Osiris-DevWorks/smart-citizen/issues](https://github.com/Osiris-DevWorks/smart-citizen/issues)에 버그 보고서를 제출해 주세요.

## AI 사용 성명

Smart Citizen 소스 코드의 일부는 Anthropic의 AI 코딩 어시스턴트인 **Claude**의 도움으로 작성되었습니다. 생성된 코드는 병합되기 전에 **인간 관리자가 검토하고 승인**합니다. AI는 직접 커밋하지 않으며, 다른 모든 코드 기여와 동일하게 취급됩니다: 오직 그 자체의 가치로만 읽고, 테스트하고, 수용합니다.

구체적으로:

- AI 지원은 생성기, 분류기, 리팩터링, 테스트의 개발을 가속화합니다. AI 도움으로 작성된 커밋은 커밋 메시지에 `Co-Authored-By: Claude` 트레일러를 포함하여 이력을 감사할 수 있게 합니다.
- 모든 Star Citizen 게임 데이터 파싱 로직, 임무 분류, 텍스트 처리 규칙은 인간 관리자가 설계하며 실제 DataForge 캐시 샘플을 기준으로 검증합니다.
- Smart Citizen의 인터페이스 및 문서 번역 중 일부는 인간 번역이 도착할 때까지 AI가 임시로 생성합니다. 이는 `languages/TRANSLATIONS.md`에 언어별, 텍스트별로 추적되며, 인간 번역이 도착하면 교체됩니다. 기존 인간 번역은 AI가 절대 수정하지 않습니다.
- **애플리케이션 자체에는 AI나 머신러닝 기능이 전혀 포함되어 있지 않습니다.** Smart Citizen은 어떤 모델도 번들로 포함하지 않으며, 실행 시 어떤 AI 서비스도 호출하지 않고, 편집 내용이나 Star Citizen 게임 데이터를 AI 제공업체로 전송하지 않습니다.
- Safe Citizen의 음성 대사는 출시 전에 음성 합성 모델로 만들었습니다(위의 크레딧 참고). 앱은 그 녹음을 재생할 뿐이며, 어떤 모델도 실행하지 않습니다.

## 법적 문제 신고

Smart Citizen이 귀하가 보유한 저작권, 상표, 또는 기타 권리를 침해한다고 생각되거나, 앱이 데이터를 어떻게 처리하는지에 대한 질문이 있으시면, issue를 열거나 [Osiris DevWorks Discord](https://discord.gg/BNzRegKZ7k)를 통해 관리자에게 연락하세요.
