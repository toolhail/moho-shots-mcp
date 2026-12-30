# Working with existing Moho projects, library characters, images and sound

- `moho_inspect` lists layers, bones and movement of any `.moho` and shows three pictures. It never changes the file.
- `moho_library "dog"` finds artwork that came with the person's Moho. It is theirs to use in films; don't share the files themselves.
- Bring art in: `use "C:/art/fox.moho" "Fox" at 0.4,-0.3 scale 0.6 { }`. All its movement comes along, and so do links to its images.
  Leave the layer name out to bring in everything. Its own camera and length stay behind.
- Characters with many views usually hold a switch layer. Choosing a view is quicker in the Moho window.
- Projects from Moho 11 or older (`.anme`) must be opened and saved in Moho first.
- `moho_open` opens a finished shot for work by hand. Changes made there stay in the `.moho` file, so give a new version another shot name.
- Smart bone actions, 3D models and mesh warps are kept inside used projects, but the scene format can't create them.
- Voice: `sound "line.wav" start 0.5s`, then `talk 0.5s "the words" 2.1s` with the recording's length. The movie gets the sound.
