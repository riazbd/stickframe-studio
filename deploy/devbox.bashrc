# StickFrame dev box (stickframe-dev on the VPS)
export PS1='\[\e[1;36m\]sf-dev\[\e[0m\]:\w$ '
git config --global user.name  >/dev/null || git config --global user.name  "Claude Duet"
git config --global user.email >/dev/null || git config --global user.email "duet@users.noreply.github.com"
git config --global pull.rebase true
alias t='python -m pytest tests -m "not slow and not live" -q -p no:cacheprovider'
alias tslow='python -m pytest tests -m slow -q -p no:cacheprovider'
alias plog='tail -n 200 /prod/logs/*.log 2>/dev/null | tail -n 200'
alias pdb='sqlite3 -readonly /prod/data/agency.db'
cat <<'TXT'
StickFrame dev box. /src = your git clone (branch main). /work = scratch data. /prod = production data (live! read, don't write).
  t                fast tests (~30 s)          tslow   render tests (slow)
  pdb              production agency DB (read-only), e.g.  pdb "select id,status,fmt,title,error from videos order by rowid desc limit 10"
  git pull; ...edit...; t; git commit -am "msg"; git push   -> GitHub tests+ships it to production (watch Actions)
Read /src/DUET.md first.
TXT
