; Inno Setup – file cài đặt Alonhadat Auto Up
; Build: ISCC.exe AlonhadatAutoUp.iss  (chạy BUILD-SETUP.bat ở thư mục cha)

#define AppName "Alonhadat Auto Up"
#define AppVersion "1.5.0"
#define AppExe "AlonhadatAutoUp.exe"

[Setup]
AppId={{6B3C2E1A-4F7D-4B8E-9C21-A1D0A7A5E0B1}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppName}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Cài cho người dùng hiện tại, không cần quyền Admin
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=output
OutputBaseFilename=AlonhadatAutoUp-Setup-{#AppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "vi"; MessagesFile: "compiler:Default.isl"

[Messages]
SetupAppTitle=Cài đặt
SetupWindowTitle=Cài đặt %1
WelcomeLabel1=Cài đặt [name]
WelcomeLabel2=Chương trình sẽ cài [name/ver] lên máy tính của bạn.%n%nNên đóng các chương trình khác trước khi tiếp tục.
ButtonBack=< &Quay lại
ButtonNext=&Tiếp >
ButtonInstall=&Cài đặt
ButtonCancel=Hủy
ButtonFinish=&Hoàn tất
ButtonBrowse=&Chọn...
SelectDirLabel3=[name] sẽ được cài vào thư mục sau.
SelectDirBrowseLabel=Bấm Tiếp để tiếp tục. Muốn chọn thư mục khác, bấm Chọn.
SelectTasksLabel2=Chọn các tác vụ thêm rồi bấm Tiếp.
ReadyLabel1=Sẵn sàng cài đặt [name].
ReadyLabel2a=Bấm Cài đặt để bắt đầu.
InstallingLabel=Đang cài [name], vui lòng chờ...
FinishedHeadingLabel=Đã cài xong [name]
FinishedLabel=[name] đã được cài lên máy. Mở bằng biểu tượng ngoài Desktop hoặc trong Start menu.
RunEntryExec=Mở %1
ExitSetupTitle=Thoát cài đặt
ExitSetupMessage=Chưa cài xong. Thoát bây giờ thì chương trình sẽ không được cài.%n%nThoát cài đặt?
WizardSelectDir=Chọn thư mục cài đặt
WizardSelectTasks=Tác vụ thêm
WizardReady=Sẵn sàng cài đặt
WizardInstalling=Đang cài đặt
ConfirmUninstall=Gỡ hoàn toàn %1 (kể cả cài đặt, tài khoản đã lưu và nhật ký)?
UninstalledAll=Đã gỡ %1 khỏi máy.

[Tasks]
Name: "desktopicon"; Description: "Tạo biểu tượng ngoài Desktop"; GroupDescription: "Biểu tượng:"

[Files]
Source: "dist\AlonhadatAutoUp\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "\_internal\selenium\webdriver\common\linux-*,\_internal\selenium\webdriver\common\macos"
Source: "HUONG-DAN-SU-DUNG.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Hướng dẫn sử dụng"; Filename: "{app}\HUONG-DAN-SU-DUNG.txt"
Name: "{group}\Gỡ cài đặt {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\HUONG-DAN-SU-DUNG.txt"; Description: "Xem hướng dẫn sử dụng"; Flags: postinstall shellexec skipifsilent unchecked
Filename: "{app}\{#AppExe}"; Description: "Mở {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/C taskkill /F /IM {#AppExe}"; Flags: runhidden; RunOnceId: "KillApp"

[UninstallDelete]
; Xóa cài đặt (có mật khẩu), nhật ký, danh sách tin
Type: filesandordirs; Name: "{localappdata}\AlonhadatAutoUp"
