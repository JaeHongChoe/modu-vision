"""The PowerShell of the line PC: mistakes that only Windows PowerShell 5.1 shows, found while reading on any system."""
import json
import os
from pathlib import Path
import re
import subprocess

import pytest

import line_platform as platform

ROOT = Path(__file__).resolve().parents[2]
INTEGRATIONS = ROOT / "integrations"
INSTALL = INTEGRATIONS / "windows" / "install.ps1"
SCRIPTS = sorted(INTEGRATIONS.rglob("*.ps1"))
native = pytest.mark.skipif(os.name != "nt", reason="requires Windows")

# Enums of System.Security.AccessControl whose underlying type is a byte. 5.1 has no bitwise operator for them.
BYTE_ENUM = r"(?:\$[\w.]+\.(?:AceFlags|AceType)\b|\[[\w.]*(?:AceFlags|AceType)\]::\w+)"
BITWISE = r"-(?:band|bor|bxor)\b"
UNCAST = re.compile(rf"(?<!\[int\]){BYTE_ENUM}\s*{BITWISE}|{BITWISE}\s*{BYTE_ENUM}", re.I)


def texts():
    found = [(path.name, path.read_text(encoding="utf-8-sig")) for path in SCRIPTS]
    carriers = [ROOT / ".github/workflows/line-windows.yml", *(INTEGRATIONS / "gateway").glob("*.py")]
    return found + [(path.name, path.read_text(encoding="utf-8")) for path in carriers]


def test_the_check_recognizes_the_expression_that_failed():
    old = "if ($ace.AceFlags -band [Security.AccessControl.AceFlags]::InheritOnly) { continue }"
    assert UNCAST.search(old)
    assert UNCAST.search("[int]$ace.AceFlags -band [Security.AccessControl.AceFlags]::InheritOnly")
    assert not UNCAST.search("[int]$ace.AceFlags -band [int][Security.AccessControl.AceFlags]::InheritOnly")


def test_no_bitwise_operator_on_a_byte_enum():
    assert len(SCRIPTS) >= 3
    assert [(name, hit.group()) for name, text in texts() for hit in UNCAST.finditer(text)] == []


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda path: path.name)
def test_a_script_with_korean_text_has_a_byte_order_mark(path):
    data = path.read_bytes()
    assert data.isascii() or data.startswith(b"\xef\xbb\xbf")


def test_installer_and_services_name_the_same_accounts_and_rights():
    text = INSTALL.read_text(encoding="utf-8-sig")
    names = dict(re.findall(r"^\$(\w+) = \[Security\.Principal\.SecurityIdentifier\]::new\('([^']+)'\)$", text, re.M))
    names |= {name: platform.service_sid(service)
              for name, service in re.findall(r"^\$(\w+) = Get-LineSid '(\w+)'$", text, re.M)}
    trusted = re.search(r"^\$trusted = @\((.+)\)$", text, re.M).group(1)
    assert {names[name] for name in re.findall(r"\$(\w+)\.Value", trusted)} == platform.TRUSTED
    more = re.findall(r"\$allowed = \$trusted \+ \(Get-LineSid '(\w+)'\)\.Value", text)
    assert platform.TRUSTED | {platform.service_sid(name) for name in more} == platform.ANCESTORS
    masks = re.search(r"\$mask = if \(\$Ancestor\) \{ (0x\w+) \} else \{ (0x\w+) \}", text).groups()
    assert [int(mask, 16) for mask in masks] == [platform.REPLACE, platform.WRITE]
    assert re.findall(r"SecurityIdentifier\.Value -eq '([^']+)'", text) == [platform.CREATOR_OWNER]


INHERITED = f"AccessAllowed,{platform.service_sid('TrustedInstaller')},2032127"


@pytest.mark.parametrize("entries,children,installed,safe", [
    ([INHERITED], [], True, True),
    ([INHERITED], [], False, False),  # what the line installation creates never holds it
    ([INHERITED], ["AccessAllowed,S-1-3-0,268435456"], True, True),
    ([INHERITED], ["AccessAllowed,S-1-5-11,268435456"], True, False),
    ([INHERITED, "AccessAllowed,S-1-5-11,1048854"], [], True, False),  # the grant of the fixture: 0x100116
    ([INHERITED, "AccessAllowed,S-1-3-0,268435456"], [], True, False),
])
def test_the_servicing_account_counts_only_for_the_installed_python(entries, children, installed, safe):
    item = {"owner": platform.SYSTEM, "entries": entries, "children": children}
    assert platform._safe(item, installed=installed) is safe


def _icacls(path, *args):
    subprocess.run(["icacls", str(path), *args], check=True, capture_output=True)


@native
def test_installer_and_services_judge_real_folders_alike(tmp_path):
    full, servicing = "(OI)(CI)F", platform.service_sid("TrustedInstaller")
    grants = {
        "protected": [], "writable": ["*S-1-5-11:W"], "children writable": ["*S-1-5-11:(OI)(CI)(IO)W"],
        "readable": ["*S-1-5-32-545:(OI)(CI)RX"], "generic write": ["*S-1-5-11:(GW)"],
        "servicing account": [f"*{servicing}:{full}"], "creator": ["*S-1-3-0:(OI)(CI)(IO)F"],
        "delete child": ["*S-1-5-11:(DC)"],
    }
    folders = {}
    for name, extra in {**grants, "foreign owner": []}.items():
        folder = folders[name] = tmp_path / name
        folder.mkdir()
        _icacls(folder, "/setowner", "*S-1-5-32-544")
        _icacls(folder, "/inheritance:r", "/grant:r", f"*S-1-5-32-544:{full}", f"*S-1-5-18:{full}",
                *(part for grant in extra for part in ("/grant", grant)))
    _icacls(folders["foreign owner"], "/setowner", "*S-1-5-32-545")
    modes = {"": {}, "Ancestor": {"ancestor": True}, "Installed": {"installed": True}}
    # Only the declarations up to the check itself: nothing of the installation runs.
    script = r"""
$ast = [Management.Automation.Language.Parser]::ParseFile($env:MODU_SCRIPT, [ref]$null, [ref]$null)
$wanted = foreach ($part in $ast.EndBlock.Statements) {
    if ($part -is [Management.Automation.Language.FunctionDefinitionAst] -and $part.Name -in 'Get-LineSid','Assert-LineItem') { $part.Extent.Text }
    if ($part -is [Management.Automation.Language.AssignmentStatementAst] -and
        $part.Left.Extent.Text -in '$admin','$system','$gateway','$collector','$trusted') { $part.Extent.Text }
}
. ([scriptblock]::Create($wanted -join "`n"))
$rows = @(foreach ($path in ($env:MODU_PATHS | ConvertFrom-Json)) {
    foreach ($mode in '','Ancestor','Installed') {
        $options = @{ Shallow = $true }
        if ($mode) { $options[$mode] = $true }
        try { Assert-LineItem $path @options; $answer = '' } catch { $answer = $_.Exception.Message }
        @{ path = $path; mode = $mode; answer = $answer }
    }
})
ConvertTo-Json -InputObject $rows -Compress
"""
    rows = platform._powershell(script, timeout=60, MODU_SCRIPT=str(INSTALL),
                                MODU_PATHS=json.dumps([str(path) for path in folders.values()]))
    installer = {(Path(row["path"]).name, row["mode"]): not row["answer"] for row in rows}
    services = {(name, mode): platform._safe(platform._path_chain(path)[0], **options)
                for name, path in folders.items() for mode, options in modes.items()}
    assert installer == services, rows
    accepted = {key for key, safe in services.items() if safe}
    assert {name for name, mode in accepted if mode == ""} == {"protected", "readable"}
    assert {name for name, mode in accepted if mode == "Installed"} == {"protected", "readable", "servicing account", "creator"}
    # Every refusal comes from the rule, never from a script that broke on the way.
    assert all(str(row["path"]) in row["answer"] for row in rows if row["answer"]), rows


@native
def test_both_queries_read_the_same_access_list(tmp_path, monkeypatch):
    # What a PowerShell 7 window hands to the programs it starts.
    monkeypatch.setenv("PSModulePath", str(Path(os.environ["ProgramFiles"]) / "PowerShell" / "7" / "Modules"))
    path = tmp_path / "key.env"
    path.touch()

    def plain(chain):  # Get-Acl sorts the entries; the rule adds them up per account, so their order says nothing
        return [(item["owner"], sorted(item["entries"])) for item in chain]

    chain = platform._path_chain(path)
    assert plain(chain) == plain(platform._powershell(platform._ACL, MODU_ACL_PATH=str(path)))

