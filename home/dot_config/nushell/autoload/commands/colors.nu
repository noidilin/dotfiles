# Release artifacts are installed, never generated in personal configuration.
def stylus-run [operation: string] {
    let config = ($env.XDG_CONFIG_HOME | path join 'achroma')
    let data = $env.XDG_DATA_HOME
    let cache = ($env.XDG_CACHE_HOME | path join 'achroma')
    with-env { MISE_AUTO_INSTALL: '0', MISE_EXEC_AUTO_INSTALL: '0' } {
        mise exec -- python ($config | path join 'install.py') $operation '--snapshot' ($config | path join 'snapshot.json') '--data' $data '--cache' $cache
    }
}

def stylus-build [] {
    error make { msg: 'Local generation moved to noidilin/achroma. Use stylus-check or stylus-repair; see docs/achroma-stylus.md.' }
}

def stylus-update [] {
    error make { msg: 'Update the reviewed release pin with scripts/achroma/update.py; see docs/achroma-stylus.md.' }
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

def style-carapace [] {
  carapace --style "carapace.Description=fg-#4e4e4e,italic"
  carapace --style "carapace.Error=fg-#b07878,bold"
  carapace --style "carapace.Usage=fg-#9d9d9d"
  carapace --style "carapace.Value=fg-#878787"
  carapace --style "carapace.FlagArg=fg-#707070"
  carapace --style "carapace.FlagMultiArg=fg-#707070"
  carapace --style "carapace.FlagNoArg=fg-#5d5d5d"
  carapace --style "carapace.FlagOptArg=fg-#5d5d5d"
  carapace --style "carapace.Highlight1=fg-#dcdcdc"
  carapace --style "carapace.Highlight2=fg-#c0c0c0"
  carapace --style "carapace.Highlight3=fg-#aaaaaa"
  carapace --style "carapace.Highlight4=fg-#8e8e8e"
  carapace --style "carapace.Highlight5=fg-#7f7f7f"
  carapace --style "carapace.Highlight6=fg-#686868"
  carapace --style "carapace.Highlight7=fg-#7b7974"
  carapace --style "carapace.Highlight8=fg-#8e8b85"
  carapace --style "carapace.Highlight9=fg-#97948c"
  carapace --style "carapace.Highlight10=fg-#a19d97"
  carapace --style "carapace.Highlight11=fg-#b4b0a7"
  carapace --style "carapace.Highlight12=fg-#bdbab2"
  carapace --style "carapace.KeywordAmbiguous=fg-#5d5d5d"
  carapace --style "carapace.KeywordNegative=fg-#c8a492"
  carapace --style "carapace.KeywordPositive=fg-#778777"
  carapace --style "carapace.KeywordUnknown=fg-#4e4e4e"
  carapace --style "carapace.LogLevelCritical=fg-#b07878,bold"
  carapace --style "carapace.LogLevelDebug=fg-#707070"
  carapace --style "carapace.LogLevelError=fg-#b07878"
  carapace --style "carapace.LogLevelFatal=fg-#b07878,bold"
  carapace --style "carapace.LogLevelInfo=fg-#4e4e4e"
  carapace --style "carapace.LogLevelTrace=fg-#5d5d5d"
  carapace --style "carapace.LogLevelWarning=fg-#c8a492"
}
