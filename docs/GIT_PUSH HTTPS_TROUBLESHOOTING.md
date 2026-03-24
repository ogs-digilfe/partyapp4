# [My Dev Handbook] GitHub HTTPS Push トラブルシューティング

## 発生したエラー

```bash
remote: No anonymous write access.
fatal: Authentication failed for 'https://github.com/Sen-Megaten4649/partyapp.git/'
Error: connect ECONNREFUSED /run/user/1000/vscode-git-xxxxx.sock
```

### 原因

- VSCode Remote SSH が内部で利用する `vscode-git-agent` がクラッシュしており、Git の認証（Personal Access Token）が GitHub に渡っていなかった。
- つまり、**VSCode が Git の認証処理を奪って途中で失敗していた**。

---

## ✅ 解決方法（成功した手順）

### 方法 ①：VSCode を経由せず、Mac のローカルターミナルから push

1. **Mac のローカルターミナルを開く**
2. **リモート VM へ SSH ログイン**
   ```bash
   ssh partyapp
   ```
3. **リポジトリへ移動**
   ```bash
   cd ~/partyapp/partyapp
   ```
4. **push を実行**
   ```bash
   git push origin HEAD
   このあとユーザー名、githubに設定したPersonal Access Token(classic)を入力
   ```

→ ✅ 正常に Personal Access Token 認証が通り、push 成功。

---

## 代替方法（VSCode 経由でも動かす場合）

### 方法 ②：credential.helper をリセットして手動認証

```bash
git config --global --unset credential.helper
git config --system --unset credential.helper
git config --global credential.helper store
```

その後：

```bash
git push origin HEAD
```

→ GitHub ログインを求められたら：

- **Username**：GitHub ユーザー名（例：Sen-Megaten4649）
- **Password**：Personal Access Token（PAT）

これで `.git-credentials` に保存され、次回からは再入力不要。

---

## 参考：発行したトークンの条件

- 種類：Personal Access Token (classic)
- 権限スコープ：`repo`
- 期限：90 日

---

## 根本原因の技術的背景

- VSCode Remote SSH は、Node.js ベースの credential helper を `/run/user/<uid>/vscode-git-*.sock` で動かしている。
- このプロセスが落ちると、GitHub 認証が通らなくなる。
- そのため、**Remote 経由で push するより、SSH ログイン後に CLI で push する方が安定**。

---

## 推奨運用

- 普段は HTTPS を利用してよいが、VSCode Remote 経由では push せず、ローカルから SSH 接続して push する。
- どうしても VSCode 内で完結させたい場合は、credential.helper を固定して再設定する。
