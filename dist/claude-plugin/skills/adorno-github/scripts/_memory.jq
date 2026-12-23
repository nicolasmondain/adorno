# Rule IDs only. Neither note text nor paths from the session's recall belong in the journal.
def memory_id:
  type == "string" and test("\\A(?![.]{1,2}/)[A-Za-z0-9_.-]+/rules#(?![.]{1,2}\\z)[A-Za-z0-9_.-]+\\z");

def recalled($repo; $repos):
  select(has("agent:adorno") and all(.[]; length == 1))
  | map_values(.[0])
  | .["agent:adorno"].memory as $root
  | select(all(.[]; . == {memory:null} and $root == null or
      (.memory == $root and ($root | type == "string" and length > 0)
       and all(.applied, .confirmed, .observed; type == "array"))))
  | map_values([.applied[]?, .confirmed[]?, .observed[]? | .id | select(memory_id)] | unique)
  | ([.[][] | split("/")[0] | ascii_downcase] | unique) as $names
  | select(($names | length) <= 1 and ($names == [] or
      (($repo == "" or $names[0] == ($repo | ascii_downcase)) and ($repos == [] or ($repos | index($names[0]))))));
