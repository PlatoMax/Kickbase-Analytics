import shutil
import pulp

cbc_path = shutil.which("cbc") or "/opt/homebrew/bin/cbc"
solver = pulp.COIN_CMD(path=cbc_path, msg=False)


def _get_team_key(player):
    team_id = player.get("team_id")
    if team_id is not None and str(team_id).strip() != "":
        return f"id:{str(team_id).strip()}"

    team_name = player.get("team_name")
    if team_name is not None and str(team_name).strip() != "":
        return f"name:{str(team_name).strip()}"

    return None


def run_optimizer(market_players, squad_players, budget, predictions, max_players_per_team=3):
    # Umwandeln, da ursprüngliches Format Liste von Dictionaries war
    market_players = {
        p["player_id"]: {
            **p,
            "points": predictions.get(p["player_id"], 0.0)
        }
        for p in market_players
    }

    squad_players = {
        p["player_id"]: {
            **p,
            "points": predictions.get(p["player_id"], 0.0)
        }
        for p in squad_players
    }

    prob = pulp.LpProblem("Kickbase_Optimizer", pulp.LpMaximize)

    buy = pulp.LpVariable.dicts(
        "Buy", market_players.keys(), cat="Binary"
    )
    keep = pulp.LpVariable.dicts(
        "Keep", squad_players.keys(), cat="Binary"
    )
    sell = pulp.LpVariable.dicts(
        "Sell", squad_players.keys(), cat="Binary"
    )

    # Zielfunktion
    prob += (
        pulp.lpSum(
            market_players[p]["points"] * buy[p]
            for p in market_players
        )
        +
        pulp.lpSum(
            squad_players[p]["points"] * keep[p]
            for p in squad_players
        )
    )

    # Budget
    prob += (
        pulp.lpSum(
            market_players[p]["player_price"] * buy[p]
            for p in market_players
        )
        -
        pulp.lpSum(
            squad_players[p]["player_price"] * sell[p]
            for p in squad_players
        )
        <= budget
    )

    # Jeder Spieler im bestehenden Kader:
    # entweder behalten oder verkaufen
    for s in squad_players:
        prob += keep[s] + sell[s] == 1

    # Torwart: genau 1
    gk_sum = (
        pulp.lpSum(
            buy[p]
            for p in market_players
            if market_players[p]["player_pos"] == 1
        )
        +
        pulp.lpSum(
            keep[p]
            for p in squad_players
            if squad_players[p]["player_pos"] == 1
        )
    )
    prob += gk_sum == 1

    # Abwehr: 3-5
    def_sum = (
        pulp.lpSum(
            buy[p]
            for p in market_players
            if market_players[p]["player_pos"] == 2
        )
        +
        pulp.lpSum(
            keep[p]
            for p in squad_players
            if squad_players[p]["player_pos"] == 2
        )
    )
    prob += def_sum >= 3
    prob += def_sum <= 5

    # Mittelfeld: 2-6
    mf_sum = (
        pulp.lpSum(
            buy[p]
            for p in market_players
            if market_players[p]["player_pos"] == 3
        )
        +
        pulp.lpSum(
            keep[p]
            for p in squad_players
            if squad_players[p]["player_pos"] == 3
        )
    )
    prob += mf_sum >= 2
    prob += mf_sum <= 6

    # Angriff: 1-4
    st_sum = (
        pulp.lpSum(
            buy[p]
            for p in market_players
            if market_players[p]["player_pos"] == 4
        )
        +
        pulp.lpSum(
            keep[p]
            for p in squad_players
            if squad_players[p]["player_pos"] == 4
        )
    )
    prob += st_sum >= 1
    prob += st_sum <= 4

    # Kadergröße = 11
    new_squad_sum = (
        pulp.lpSum(buy[p] for p in market_players)
        +
        pulp.lpSum(keep[p] for p in squad_players)
    )
    prob += new_squad_sum == 11

    # Max. Spieler pro Verein (Standard: 3)
    if max_players_per_team is not None:
        players_by_team = {}
        for p_id, player in market_players.items():
            team_key = _get_team_key(player)
            if team_key is not None:
                players_by_team.setdefault(team_key, {"market": [], "squad": []})["market"].append(p_id)

        for p_id, player in squad_players.items():
            team_key = _get_team_key(player)
            if team_key is not None:
                players_by_team.setdefault(team_key, {"market": [], "squad": []})["squad"].append(p_id)

        for team_players in players_by_team.values():
            team_sum = (
                pulp.lpSum(buy[p] for p in team_players["market"])
                +
                pulp.lpSum(keep[p] for p in team_players["squad"])
            )
            prob += team_sum <= max_players_per_team

    prob.solve(solver)

    status = pulp.LpStatus[prob.status]

    hold = [
        squad_players[player]
        for player in squad_players
        if keep[player].varValue == 1.0
    ]

    buy_players = [
        market_players[player]
        for player in market_players
        if buy[player].varValue == 1.0
    ]

    sell_players = [
        squad_players[player]
        for player in squad_players
        if sell[player].varValue == 1.0
    ]

    return {
        "status": status,
        "buy": buy_players,
        "sell": sell_players,
        "hold": hold
    }