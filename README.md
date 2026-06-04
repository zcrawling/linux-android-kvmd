# Galaxy Tab USB KVM

노트북의 키보드와 터치패드를 ADB USB로 연결된 Galaxy Tab에서 쓰기 위한 작은 software kvm daemon입니다.

## Focus-independent Daemon

`tablet_kvmd.py`는 kvm daemon입니다. Linux 입력 장치를 직접 읽고, 태블릿 모드에서는 `EVIOCGRAB`으로 GNOME/fcitx가 입력을 먼저 먹지 못하게 합니다.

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
