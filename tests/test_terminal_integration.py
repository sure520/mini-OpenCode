"""Integration test for CrossPlatformTerminal - actual command execution."""

import sys
from mini_opencode.tools.terminal.terminal import CrossPlatformTerminal


def test_actual_command_execution():
    """Test actual command execution on current platform."""
    
    print(f"\nPlatform: {sys.platform}")
    
    with CrossPlatformTerminal() as terminal:
        print(f"Shell: {terminal.shell}")
        print(f"CWD: {terminal.cwd}")
        
        # Test different commands based on platform
        if sys.platform == "win32":
            # Windows PowerShell commands
            result = terminal.execute("Write-Output 'Hello from PowerShell'")
            print(f"\nPowerShell command result: {result}")
            assert "Hello from PowerShell" in result
            
            result = terminal.execute("Get-Location")
            print(f"Get-Location result: {result}")
            assert result != ""
        else:
            # Unix/Linux commands
            result = terminal.execute("echo 'Hello from Bash'")
            print(f"\nBash command result: {result}")
            assert "Hello from Bash" in result
            
            result = terminal.execute("pwd")
            print(f"pwd result: {result}")
            assert result != ""
        
        # Test cross-platform command
        result = terminal.execute("python --version")
        print(f"\nPython version: {result}")
        assert "Python" in result or "python" in result.lower()
        
        print("\n✅ All actual command tests passed!")


if __name__ == "__main__":
    test_actual_command_execution()
