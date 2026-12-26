# Release artifacts are installed, never generated in personal configuration.
def stylus-run [operation: string] {
    let config = ($env.XDG_CONFIG_HOME | path join 'achroma')
    let data = $env.XDG_DATA_HOME
    let cache = ($env.XDG_CACHE_HOME | path join 'achroma')
    with-env { MISE_AUTO_INSTALL: '0', MISE_EXEC_AUTO_INSTALL: '0' } {
        mise exec -- python ($config | path join 'install.py') $operation '--snapshot' ($config | path join 'snapshot.json') '--data' $data '--cache' $cache
    }
}

def stylus-examine [file?: path] {
    if $file == null {
        open ($env.XDG_DATA_HOME | path join 'achroma' 'stylus' 'build-report.json')
    } else {
        open $file
    }
}

def stylus-check [] {
    stylus-run verify
}

def stylus-repair [] {
    stylus-run repair
}
