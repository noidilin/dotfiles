export def init-os-env [] {
	use std

  match $nu.os-info.name {
    "macos" => {
      # Supply missing defaults without changing inherited tool precedence.
      { PATH: ($env.PATH | append ['/opt/homebrew/bin' '/usr/local/bin' '/usr/bin' '/bin'] | uniq) }
    }
    "windows" => {
      with-env { PATH: $env.PATH } {
        std path add '~/.local/bin'
        {
          PATH: $env.PATH
          YAZI_FILE_ONE: ($nu.home-dir | path join 'scoop' 'apps' 'git' 'current' 'usr' 'bin' 'file.exe')
        }
      }
    }
    "linux" => {
      { PATH: $env.PATH }
    }
    "android" => {
      { PATH: $env.PATH }
    }
    _ => {
        { PATH: $env.PATH }
		}
	}
}
