# Rule IDs only. Neither note text nor paths from the session's recall belong in the journal.
def memory_id:
  type == "string" and test("\\A(?![.]{1,2}/)[A-Za-z0-9_.-]+/rules#(?![.]{1,2}\\z)[A-Za-z0-9_.-]+\\z");

def recalled($repo):
  select(length == 1) | .[0] | objects
  | if . == {memory:null} then []
    else select((.memory | type == "string" and length > 0) and all(.applied, .confirmed, .observed; type == "array"))
    | [.applied[], .confirmed[], .observed[] | .id | select(memory_id)
       | select($repo == "" or (ascii_downcase | startswith(($repo | ascii_downcase) + "/")))] | unique
    end;
