# Galaxy Tab USB KVM

노트북의 키보드와 터치패드를 ADB USB로 연결된 Galaxy Tab에서 쓰기 위한 작은 `scrcpy` 래퍼입니다.

## 가능 여부

가능합니다. 다만 직접 `adb shell input ...`으로 키/마우스를 하나씩 보내는 방식은 느리고 한글 조합도 안정적이지 않습니다. 이 스크립트는 `scrcpy`의 `UHID` 키보드/마우스 모드를 사용합니다. 태블릿 입장에서는 실제 물리 키보드와 마우스가 연결된 것처럼 동작하므로, 한글 입력은 Android/Samsung 키보드의 물리 키보드 설정에서 처리됩니다.

## 설치

```bash
sudo apt update
sudo apt install adb scrcpy
chmod +x ./tablet-kvm.sh
```

`scrcpy`는 `2.4` 이상을 권장합니다. 배포판 패키지가 너무 오래되면 최신 `scrcpy`를 설치해야 `--keyboard=uhid`와 `--mouse=uhid`가 제대로 동작합니다.

## 최초 한글 설정

1. 태블릿에서 USB 디버깅을 켜고 노트북에 USB로 연결합니다.
2. RSA 허용 팝업이 뜨면 허용합니다.
3. 아래 명령으로 Android 물리 키보드 설정을 엽니다.

```bash
./tablet-kvm.sh --keyboard-settings
```

4. 태블릿 설정에서 `Physical keyboard`/`물리 키보드` 레이아웃을 한국어와 영어 입력에 맞게 설정합니다. 삼성 키보드나 Gboard에서 두벌식 한글과 English/US 레이아웃이 활성화되어 있어야 합니다.
5. 한글만 되고 영어가 안 되면 태블릿의 입력언어가 한글 모드에 고정된 상태일 가능성이 큽니다. 삼성 물리 키보드 언어 전환 단축키를 켠 뒤, 태블릿 텍스트 입력칸이 포커스된 상태에서 `Shift+Space` 또는 `Ctrl+Space`를 눌러보세요.

입력기 설정 화면을 열려면:

```bash
./tablet-kvm.sh --input-settings
```

`Shift+Space`와 `Ctrl+Space`를 둘 다 언어 전환으로 켜려면:

```bash
./tablet-kvm.sh --language-shortcut both
```

삼성 키보드의 물리 키보드 언어 전환이 계속 말을 안 들으면, 삼성 물리 키보드 subtype을 우회하는 텍스트 주입 모드를 테스트할 수 있습니다.

```bash
./tablet-kvm.sh --text-keyboard
```

## 실행

태블릿 화면은 실제 태블릿을 보고, 노트북 입력만 넘기려면:

```bash
./tablet-kvm.sh
```

노트북에서도 화면 미러링을 같이 보려면:

```bash
./tablet-kvm.sh --mirror
```

기본 focus/capture 창 크기는 `1600x1000`이고 항상 위에 뜹니다. 더 크게 쓰려면:

```bash
./tablet-kvm.sh --window-size 1900x1100
```

아예 전체화면 focus/capture 창으로 쓰려면:

```bash
./tablet-kvm.sh --fullscreen
```

현재 연결된 장치가 하나면 자동 선택합니다. 여러 장치가 있으면:

```bash
adb devices -l
./tablet-kvm.sh --serial <ADB_SERIAL>
```

## 노트북 ↔ 태블릿 토글

기본값은 `Right Ctrl`로 마우스 캡처를 토글합니다. UHID 마우스 모드에서는 scrcpy 창이 포커스를 가진 동안 노트북 포인터가 사라지고 태블릿 포인터가 움직입니다. 토글 키를 누르면 노트북으로 제어가 돌아옵니다.

`Right Ctrl`은 scrcpy의 캡처 토글만 담당합니다. GNOME의 `Alt+Tab`, `Win+D` 충돌 단축키 방향은 `Right Shift`로 따로 토글합니다.

`scrcpy 3.3.4`에서는 `lalt+lsuper`처럼 `Alt` + `Windows`를 동시에 누르는 조합 modifier가 더 이상 지원되지 않습니다. 게다가 `Alt`와 `Windows`를 토글키로 쓰면 `Alt+Tab`, `Win+D`를 태블릿에 보내기 어렵습니다. 그래서 이 스크립트는 기본 토글키를 `Right Ctrl`로 두고, `Left Alt`와 `Windows`는 태블릿에 전달되도록 비워둡니다.

다른 조합으로 바꾸고 싶으면 scrcpy의 `--shortcut-mod` 값을 그대로 넘기면 됩니다. 예를 들어 오른쪽 Ctrl을 쓰려면:

```bash
./tablet-kvm.sh --shortcut-mod rctrl
```

## Alt+Tab, Win+D 전달

GNOME/Wayland에서는 `Alt+Tab`, `Super+Tab`, `Super+D` 같은 조합을 데스크톱이 먼저 먹습니다. 이 스크립트는 기본적으로 시작할 때 관련 GNOME 전역 단축키를 임시로 비워서 `Alt+Tab`, `Win+D`가 태블릿으로 가게 합니다. 실행 중 `Right Shift`를 누르면 이 단축키들이 노트북으로 돌아오고, 다시 `Right Shift`를 누르면 태블릿으로 갑니다.

호스트 단축키를 건드리지 않으려면:

```bash
./tablet-kvm.sh --keep-host-shortcuts
```

옛 방식처럼 scrcpy가 실행되는 내내 호스트 단축키를 꺼둔 상태로 유지하려면:

```bash
./tablet-kvm.sh --static-host-shortcuts
```

내장 키보드가 아닌 다른 키보드의 `Right Shift`를 감시해야 하면:

```bash
./tablet-kvm.sh --toggle-device /dev/input/eventX
```

강제 종료 등으로 단축키가 복구되지 않았을 때는:

```bash
./tablet-kvm.sh --restore-host-shortcuts
```

정확히 `Ctrl+Shift+Tab` 같은 일반 키까지 포함한 토글이어야 한다면 GNOME/KDE 같은 데스크톱 환경의 전역 단축키에서 scrcpy 창 포커스/최소화 명령을 따로 묶는 방식이 필요합니다. Wayland에서는 이 부분이 데스크톱 환경마다 다릅니다.

## Focus-independent Daemon

`tablet_kvmd.py`는 scrcpy 창 포커스에 의존하지 않는 다음 단계 daemon입니다. Linux 입력 장치를 직접 읽고, 태블릿 모드에서는 `EVIOCGRAB`으로 GNOME/fcitx가 입력을 먼저 먹지 못하게 합니다.

드라이런:

```bash
./tablet_kvmd.py --backend log --duration 5
```

실제 AOA HID 백엔드:

```bash
./tablet_kvmd.py --backend aoa
```

전역 명령어로 등록:

```bash
sudo install -m 0755 ./tablet_kvmd.py /usr/local/bin/tablet-kvmd
tablet-kvmd --backend aoa
```

systemd user service로 등록:

```bash
mkdir -p ~/.config/systemd/user
cp ./tablet-kvmd.service ~/.config/systemd/user/tablet-kvmd.service
systemctl --user daemon-reload
systemctl --user enable --now tablet-kvmd.service
```

`--backend log`는 HID 리포트를 stdout에 출력하는 진단 모드입니다. 실제 입력 내용이 간접적으로 드러날 수 있으니 공개 로그나 장시간 사용에는 쓰지 마세요.

ADB 연결은 유지해도 됩니다. daemon의 HID 전송은 같은 USB 연결의 AOA HID control path를 사용하고, 테스트상 AOA backend 연결/해제를 반복해도 `adb devices` 연결은 유지됐습니다.

동작:

```text
Right Ctrl = 노트북/태블릿 전체 입력 모드 토글
노트북 모드 = 입력 장치 grab 해제, 모든 키/마우스가 노트북으로 감
태블릿 모드 = 입력 장치 grab, 키/마우스가 Android HID로 감
```

터치패드 제스처 처리:

```text
1손가락 = 마우스 포인터 이동
2손가락 = 마우스 휠 스크롤
3손가락 이상 = HID mouse로 표현할 수 없으므로 커서 이동으로 새지 않게 억제
```

2손가락 스크롤 기본 감도는 `0.03`입니다. 방향이나 감도가 마음에 안 들면 `--scroll-scale`을 조정합니다. 방향을 반대로 하려면 음수를 쓰면 됩니다.

```bash
./tablet_kvmd.py --backend aoa --scroll-scale -0.03
```

`tablet-kvmd.service`는 systemd user service 템플릿입니다. 경로가 맞는지 확인한 뒤 `~/.config/systemd/user/`에 연결해서 쓸 수 있습니다.

안전성 원칙:

```text
backend 연결 실패 = grab하지 않음, laptop mode 유지
전송 중 backend 오류 = 즉시 EVIOCGRAB 해제, laptop mode 복구
SIGTERM/정상 종료 = EVIOCGRAB 해제 후 종료
입력 장치 busy = grab하지 않음, laptop mode 유지
```

보안 주의사항:

```text
root로 daemon을 실행하지 마세요. 일반 사용자 + input 그룹 권한으로 충분합니다.
system service가 아니라 systemd --user service로만 실행하세요.
/usr/local/bin 등록은 symlink보다 root-owned copy를 권장합니다.
--backend log는 입력 HID 리포트를 출력하므로 민감한 입력 중에는 쓰지 마세요.
--keyboard/--pointer에는 신뢰하는 /dev/input/event* 장치만 지정하세요.
```
